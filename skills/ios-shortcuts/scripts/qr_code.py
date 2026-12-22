"""qr_code.py — draw a link as a QR code, so an iPhone's camera can open it from a computer's screen.

It makes the one size that an iCloud link needs: 33 squares wide, for up to 78 characters (version 4,
error correction level L, mask 0).
"""
from __future__ import annotations

import struct
import zlib

SIZE, WORDS, CHECK_WORDS, LONGEST = 33, 80, 20, 78
FORMAT = 0b111011111000100  # says "level L, mask 0"


def qr_squares(text):
    """The rows of the code. True is a dark square."""
    data = text.encode("utf-8")
    if len(data) > LONGEST:
        raise ValueError("a QR code of this size holds %d characters, not %d" % (LONGEST, len(data)))
    bits = "0100" + format(len(data), "08b") + "".join(format(byte, "08b") for byte in data) + "0000"
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += ([0xEC, 0x11] * WORDS)[:WORDS - len(words)]
    bits = "".join(format(word, "08b") for word in words + _check_words(words))

    rows = _patterns()
    fixed = [[square is not None for square in row] for row in rows]
    stream = iter(bits)
    for left in [*range(31, 6, -2), 4, 2, 0]:  # pairs of columns, up and down in turn, without the dotted column 6
        for y in reversed(range(SIZE)) if left % 4 > 1 else range(SIZE):
            for x in (left + 1, left):
                if not fixed[y][x]:
                    rows[y][x] = (next(stream, "0") == "1") != ((x + y) % 2 == 0)
    return rows


def _patterns():
    """The squares that are the same in every code of this size. None is a place for data."""
    rows = [[None] * SIZE for _ in range(SIZE)]
    for top, left in ((0, 0), (0, SIZE - 7), (SIZE - 7, 0)):  # the three big corners
        for y in range(max(top - 1, 0), min(top + 8, SIZE)):
            for x in range(max(left - 1, 0), min(left + 8, SIZE)):
                rows[y][x] = max(abs(y - top - 3), abs(x - left - 3)) not in (2, 4)
    for y in range(24, 29):  # the small one
        for x in range(24, 29):
            rows[y][x] = max(abs(y - 26), abs(x - 26)) != 1
    for i in range(8, SIZE - 8):  # the dotted lines
        rows[6][i] = rows[i][6] = i % 2 == 0
    rows[SIZE - 8][8] = True
    for i in range(15):
        dark = bool(FORMAT >> i & 1)
        y, x = (i + (i > 5), 8) if i < 8 else (8, 15 - i - (i > 8))
        rows[y][x] = dark
        y, x = (8, SIZE - 1 - i) if i < 8 else (SIZE - 15 + i, 8)
        rows[y][x] = dark
    return rows


def _times(a, b):
    product = 0
    while b:
        product ^= a if b & 1 else 0
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return product


def _check_words(words):
    """Reed-Solomon error correction."""
    generator, root = [1], 1
    for _ in range(CHECK_WORDS):
        generator = [a ^ _times(b, root) for a, b in zip(generator + [0], [0] + generator)]
        root = _times(root, 2)
    rest = words + [0] * CHECK_WORDS
    for i in range(len(words)):
        factor = rest[i]
        for j, part in enumerate(generator):
            rest[i + j] ^= _times(part, factor)
    return rest[-CHECK_WORDS:]


def qr_png(text, scale=12):
    """The code as a PNG picture, with the white border that a camera needs."""
    border = [False] * 4
    rows = [border + row + border for row in qr_squares(text)]
    blank = [[False] * len(rows[0])] * 4
    lines = [b"\0" + b"".join((b"\0" if dark else b"\xff") * scale for dark in row) for row in blank + rows + blank]
    side = len(lines) * scale

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(line * scale for line in lines), 9)) + chunk(b"IEND", b""))
