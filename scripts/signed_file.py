"""signed_file.py — read the shortcut inside a signed (AEA1) file, on any OS.

A signed .shortcut uses Apple's AEA1 container in its sign-only profile (0): the
content is compressed and signed, not encrypted, so any computer can read it.

    container -> segments (LZFSE) -> Apple Archive -> Shortcut.wflow (a plist)

Every segment carries the SHA-256 of its content, and it is checked here: a
damaged file raises SignedFileError and never yields a wrong shortcut. Apple's
signature is not checked here; the iPhone does that when it imports the file.

Zero dependencies: Python 3 stdlib only.
"""
from __future__ import annotations

import hashlib
import plistlib
import re
import struct
from xml.parsers.expat import ExpatError

MAGIC = b"AEA1"
MAX_CONTENT = 64 * 1024 * 1024
SIGNATURE_BLOCK = 224         # signature, key and MAC material before the root header
MAC = 32
SEGMENT_HEADER = 40           # raw size, stored size, SHA-256 of the raw bytes

# LZFSE symbol tables: extra bits per symbol. Base values follow from them.
LENGTH_BITS = (0,) * 16 + (2, 3, 5, 8)
MATCH_BITS = (0,) * 16 + (3, 5, 8, 11)
DISTANCE_BITS = tuple(i // 4 for i in range(64))
LITERAL_BITS = (0,) * 256

# The owner's name in the certificate that signs for anyone: the number of the copy that Apple keeps on iCloud.
ICLOUD_COPY = re.compile(rb"\x06\x03\x55\x04\x03\x0c\x20([0-9a-f]{32})")


class SignedFileError(ValueError):
    """The file is not a signed shortcut that can be read here."""


def _damaged():
    return SignedFileError("This signed file is damaged or incomplete, so it was not read.")


def read_signed_plist(data):
    """The shortcut inside a signed file, as a dictionary."""
    try:
        return plistlib.loads(read_signed(data))
    except SignedFileError:
        raise
    except (ValueError, ExpatError, RecursionError):
        raise _damaged() from None


def read_signed(data):
    """The shortcut inside a signed file, as the exact plist bytes that were signed."""
    try:
        return _find_shortcut(_unpack_container(data))
    except (IndexError, struct.error, UnicodeDecodeError):
        raise _damaged() from None


def icloud_link(data):
    """The iCloud link of a file that was signed for anyone, or None. It opens the copy that Apple keeps."""
    try:
        size = struct.unpack_from("<I", data, 8)[0]
        found = ICLOUD_COPY.search(plistlib.loads(data[12:12 + size])["SigningCertificateChain"][0])
    except (struct.error, ValueError, ExpatError, KeyError, IndexError, TypeError):
        return None
    return "https://www.icloud.com/shortcuts/%s" % found.group(1).decode() if found else None


# ---------------------------------------------------------------- container ----

def _unpack_container(data):
    if data[:4] != MAGIC:
        raise SignedFileError("This is not a signed .shortcut file (it has no AEA1 header).")
    profile = int.from_bytes(data[4:7], "little")
    if profile:
        raise SignedFileError("This file is encrypted (AEA1 profile %d) and cannot be read without its key. "
                              "Shortcuts writes profile 0, so it did not come from there." % profile)
    root = 12 + struct.unpack_from("<I", data, 8)[0] + SIGNATURE_BLOCK
    raw_size, file_size, segment_size, per_cluster = struct.unpack_from("<QQII", data, root)
    compression, checksum = data[root + 24:root + 25], data[root + 25]
    if raw_size > MAX_CONTENT:
        raise SignedFileError("The shortcut inside this file is too large to read (%d bytes)." % raw_size)
    if compression not in (b"e", b"-") or checksum != 2:
        raise SignedFileError("This file uses a compression or checksum that Shortcuts does not write (%r, %d)."
                              % (compression.decode("latin-1"), checksum))
    if len(data) < file_size:
        raise _damaged()

    out = bytearray()
    cluster = root + 48
    while len(out) < raw_size:
        headers = cluster + MAC
        position = headers + per_cluster * SEGMENT_HEADER + MAC + per_cluster * MAC
        before = len(out)
        for index in range(per_cluster):
            header = headers + index * SEGMENT_HEADER
            size, stored = struct.unpack_from("<II", data, header)
            if len(out) == raw_size:
                break
            segment = data[position:position + stored]
            if size > segment_size or len(out) + size > raw_size or len(segment) != stored:
                raise _damaged()
            if compression == b"e" and stored != size:
                segment = _lzfse(segment, size)
            if hashlib.sha256(segment).digest() != data[header + 8:header + SEGMENT_HEADER]:
                raise _damaged()
            out += segment
            position += stored
        if len(out) == before:
            raise _damaged()
        cluster = position
    return bytes(out)


def _find_shortcut(archive):
    """Walk the Apple Archive entries and return the content of Shortcut.wflow."""
    position = 0
    while position < len(archive):
        if archive[position:position + 4] not in (b"AA01", b"YAA1"):
            raise _damaged()
        end = position + struct.unpack_from("<H", archive, position + 4)[0]
        cursor, path, blobs = position + 6, "", []
        while cursor < end:
            key, kind = archive[cursor:cursor + 3], archive[cursor + 3:cursor + 4]
            cursor += 4
            if kind in (b"A", b"B", b"C"):              # content that follows the header
                width = {b"A": 2, b"B": 4, b"C": 8}[kind]
                blobs.append((key, int.from_bytes(archive[cursor:cursor + width], "little")))
            elif kind == b"P":                          # text, with its length in front
                width = 2 + struct.unpack_from("<H", archive, cursor)[0]
                if key == b"PAT":
                    path = archive[cursor + 2:cursor + width].decode("utf-8")
            else:                                       # flags, numbers, times and hashes
                width = {b"*": 0, b"1": 1, b"2": 2, b"4": 4, b"8": 8, b"S": 8, b"T": 12, b"F": 4,
                         b"G": 20, b"H": 32, b"I": 48, b"J": 64}.get(kind)
                if width is None:
                    raise _damaged()
            cursor += width
        position = max(end, position + 6)
        for key, size in blobs:
            if key == b"DAT" and path == "Shortcut.wflow":
                if position + size > len(archive):
                    raise _damaged()
                return archive[position:position + size]
            position += size
    raise SignedFileError("This signed file holds no shortcut.")


# -------------------------------------------------------------------- LZFSE ----

def _lzfse(data, size):
    """Decompress an LZFSE stream that must produce `size` bytes."""
    out = bytearray()
    position = 0
    while True:
        magic = data[position:position + 4]
        if magic == b"bvx$":
            break
        if magic == b"bvx-":
            length = struct.unpack_from("<I", data, position + 4)[0]
            out += data[position + 8:position + 8 + length]
            position += 8 + length
        elif magic == b"bvxn":
            stored = struct.unpack_from("<I", data, position + 8)[0]
            _lzvn_block(data[position + 12:position + 12 + stored], out, size)
            position += 12 + stored
        elif magic == b"bvx2":
            position = _lzfse_block(data, position, out, size)
        else:
            raise _damaged()
        if len(out) > size:
            raise _damaged()
    return bytes(out)


def _repeat(out, distance, count):
    """Append `count` bytes that already appeared `distance` bytes ago."""
    start = len(out) - distance
    if distance <= 0 or start < 0:
        raise _damaged()
    if distance >= count:
        out += out[start:start + count]
    else:
        out += (bytes(out[start:]) * (count // distance + 1))[:count]


def _lzvn_block(data, out, limit):
    position = distance = 0
    while len(out) <= limit:
        code = data[position]
        literals = match = 0
        if code == 0x06:                                # end of block
            return
        if code in (0x0E, 0x16):                        # padding
            position += 1
            continue
        if code >= 0xF0:                                # repeat, same distance as before
            match, width = (code & 15, 1) if code > 0xF0 else (data[position + 1] + 16, 2)
        elif code >= 0xE0:                              # literals only
            literals, width = (code & 15, 1) if code > 0xE0 else (data[position + 1] + 16, 2)
        elif 0xA0 <= code < 0xC0:                       # medium distance
            word = data[position + 1] | data[position + 2] << 8
            literals, match, distance, width = code >> 3 & 3, ((code & 7) << 2 | word & 3) + 3, word >> 2, 3
        elif 0x70 <= code < 0x80 or code >= 0xD0:
            raise _damaged()
        else:
            literals, match, low = code >> 6, (code >> 3 & 7) + 3, code & 7
            if low == 7:                                # large distance
                distance, width = data[position + 1] | data[position + 2] << 8, 3
            elif low < 6:                               # small distance
                distance, width = low << 8 | data[position + 1], 2
            elif code >= 0x40:                          # same distance as before
                width = 1
            else:
                raise _damaged()
        position += width
        out += data[position:position + literals]
        position += literals
        if match:
            _repeat(out, distance, match)
    raise _damaged()


class _BitsFromEnd:
    """Reads bits backwards from the end of a byte range, the way LZFSE stores them."""

    def __init__(self, data, start, end, unused):
        self.data, self.start, self.position = data, start, end
        self.value = self.available = 0
        if self.pull(unused):
            raise _damaged()

    def pull(self, count):
        if self.available < count:
            step = min(8, self.position - self.start)
            chunk = self.data[self.position - step:self.position]
            self.position -= step
            self.value = self.value << 8 * step | int.from_bytes(chunk, "little")
            self.available += 8 * step
            if self.available < count:
                raise _damaged()
        self.available -= count
        result = self.value >> self.available
        self.value &= (1 << self.available) - 1
        return result


def _symbol_counts(packed):
    """The 360 symbol counts of a block header, stored as variable-length codes."""
    value, counts = int.from_bytes(packed, "little"), []
    for _ in range(360):
        if not value & 1:
            count, width = value >> 1 & 1, 2
        elif value & 3 == 1:
            count, width = 2 + (value >> 2 & 1), 3
        elif value & 7 == 3:
            count, width = 4 + (value >> 3 & 3), 5
        elif value & 15 == 7:
            count, width = 8 + (value >> 4 & 15), 8
        else:
            count, width = 24 + (value >> 4 & 1023), 14
        counts.append(count)
        value >>= width
    return counts


def _decoding_table(states, counts, extra_bits):
    """state -> (bits to read, extra bits among them, next state offset, base value)"""
    table, base = [], 0
    if sum(counts) > states:
        raise _damaged()
    for count, extra in zip(counts, extra_bits):
        if count:
            shift = states.bit_length() - count.bit_length()
            split = (2 * states >> shift) - count
            for i in range(count):
                if i < split:
                    table.append((shift + extra, extra, (count + i << shift) - states, base))
                else:
                    table.append((shift - 1 + extra, extra, (i - split) << (shift - 1), base))
        base += 1 << extra
    return table


def _lzfse_block(data, position, out, limit):
    first, second, third = struct.unpack_from("<QQQ", data, position + 8)
    header_size = third & 0xFFFFFFFF
    literal_count, literal_bytes, match_count = first & 0xFFFFF, first >> 20 & 0xFFFFF, first >> 40 & 0xFFFFF
    match_bytes = second >> 40 & 0xFFFFF
    literals_at = position + header_size
    matches_at = literals_at + literal_bytes
    end = matches_at + match_bytes
    if header_size < 32 or end > len(data):
        raise _damaged()
    counts = _symbol_counts(data[position + 32:literals_at])

    table = _decoding_table(1024, counts[104:], LITERAL_BITS)
    bits = _BitsFromEnd(data, literals_at, matches_at, 7 - (first >> 60 & 7))
    states = [second >> 10 * i & 1023 for i in range(4)]
    literals = bytearray()
    for i in range(literal_count):
        width, _, offset, symbol = table[states[i & 3]]
        states[i & 3] = offset + bits.pull(width)
        literals.append(symbol)

    tables = (_decoding_table(64, counts[:20], LENGTH_BITS),
              _decoding_table(64, counts[20:40], MATCH_BITS),
              _decoding_table(256, counts[40:104], DISTANCE_BITS))
    states = [third >> 32 & 1023, third >> 42 & 1023, third >> 52 & 1023]
    bits = _BitsFromEnd(data, matches_at, end, 7 - (second >> 60 & 7))
    used = distance = 0
    for _ in range(match_count):
        values = []
        for i in range(3):
            width, extra, offset, base = tables[i][states[i]]
            raw = bits.pull(width)
            states[i] = offset + (raw >> extra)
            values.append(base + (raw & (1 << extra) - 1))
        length, match, distance = values[0], values[1], values[2] or distance
        out += literals[used:used + length]
        used += length
        if match:
            _repeat(out, distance, match)
        if len(out) > limit:
            raise _damaged()
    return end
