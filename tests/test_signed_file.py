#!/usr/bin/env python3
"""Tests for reading signed (AEA1) shortcut files on any operating system.

    python tests/test_signed_file.py

The compressed samples below were produced by Apple's reference LZFSE library,
so the decoder is checked against a known answer and not against itself.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import random
import re
import subprocess
import sys
import tempfile
import unittest

from paths import SCRIPTS, SKILL
from build_shortcut import build
from signed_file import SignedFileError, icloud_link, read_signed, read_signed_plist

# 90 actions: large enough that Apple's encoder picks LZFSE (block magic bvx2).
LZFSE_SAMPLE = (14443, "993be6104eba7aa9abfdecfd9a7d37ddc254447a6ea036275ee55b87d8fd9d24", """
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
""")
# 6 actions: small, so it picks LZVN (block magic bvxn). Most everyday shortcuts are this size.
LZVN_SAMPLE = (1155, "40657f18d576f70acf5cffbfc191de63a46a5fb1e8bce2556a7daee54f9b8583", """
YnZ4boMEAAAvAgAA4AdBQTAxFwBUWVAxRFBBVFAAAE1PRDKkAQgXVi1ORuAADgBTaG9ydGN1dC53Zmxvdxgl4A5EQVRCPwQA
AGJwbGlzdDAw0gECAyFfEBFXRldvcmsIKOpBY3Rpb25zXxAXOBTqQ2xpZW50VmVycwAb76YEDREVGR3SBQYHCF8QGjg69oAr
SWTlaWZpZXI4HfnnUGFyYW1ldABJ518QG2lzLncgHph2LmHgCC5nZXR0ZXh00gkKCwxUVVVJRF8QEFdGVAATGEEICuRfECQw
IAFQBS1ONGgPOCAB4AYxbxAnAE0AbwBuAGQAYQB5ACAAMAA6AAZADnfldABlAHIADMAOcABsyB5uAHTx7SDYPN8xACAGMwZC
BkoACOcnBkQGRgYo80gEKgjyQJoOmIIPEPAN6zFFRjBvECgAVAB1AGxohHPxbjHwBW4x8AxGEp4TFPAN6TNEREZvECoAVwBq
yIhkAG75bjLwBW408AxGFp4XGPAN5zVDQ0VvECkBDEEOaG5y824z8AVuOfAMRhqeGxzwDeQ3QkJECZJAaEZogmnxaZA08Ado
hDbwDEYenh8g8A3kOUFBQwmSUHBTCQwoiG418AXOMgA18AzgBVgyNzAwLjAuNAAIAA0AIQA7AEIARwBf4CaBAJ8ApACpALwA
4wE0ATkBPgFlAbgBvQHCAekCQAJFAkoCcQLGAssC0AL3A0oDTwNUA3sD0gAQAc4CAQDyniIA9uMAA9sGAAAAAAAAAGJ2eCQ=
""")

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
SIGNATURE_BLOCK = 224          # signature, key and MAC material before the root header
BYTES = 0xFF


def sample_workflow(count):
    """The shortcut both samples were made from."""
    return {
        "WFWorkflowClientVersion": "2700.0.4",
        "WFWorkflowActions": [{
            "WFWorkflowActionIdentifier": "is.workflow.actions.gettext",
            "WFWorkflowActionParameters": {
                "UUID": "00000000-0000-4000-8000-%012X" % (i * 7919 + 1),
                "WFTextActionText": "%s %d: water plant %d \U0001f331 \u0633\u0642\u064a "
                                    "\u0627\u0644\u0646\u0628\u0627\u062a\u0627\u062a" % (DAYS[i % 7], i, i * i),
            },
        } for i in range(count)],
    }


def unpack(sample):
    raw_size, digest, text = sample
    return raw_size, bytes.fromhex(digest), base64.b64decode("".join(text.split()))


def stored(raw):
    """A segment that is kept as-is because compressing it did not help."""
    return len(raw), hashlib.sha256(raw).digest(), raw


def archive(plist_bytes, name="Shortcut.wflow"):
    """An Apple Archive holding a folder entry and one file, as Shortcuts writes it."""
    out = b""
    for kind, path, blob in ((b"D", "", None), (b"F", name, plist_bytes)):
        fields = b"TYP1" + kind + b"PATP" + len(path).to_bytes(2, "little") + path.encode()
        fields += b"MOD2" + (0o644).to_bytes(2, "little") + b"MTMT" + bytes(12)
        if blob is not None:
            fields += b"DATB" + len(blob).to_bytes(4, "little")
        out += b"AA01" + (len(fields) + 6).to_bytes(2, "little") + fields + (blob or b"")
    return out


def container(segments, segment_size=1 << 20, per_cluster=256, profile=0, compression=b"e", raw_size=None,
              certificate=b"test certificate"):
    """A signed container around (raw size, SHA-256 of the raw bytes, stored bytes) segments."""
    auth = plistlib.dumps({"SigningCertificateChain": [certificate]}, fmt=plistlib.FMT_BINARY)
    clusters = b""
    for start in range(0, len(segments), per_cluster):
        group = segments[start:start + per_cluster]
        clusters += bytes(32)                                       # MAC of this cluster's header
        for size, digest, data in group:
            clusters += size.to_bytes(4, "little") + len(data).to_bytes(4, "little") + digest
        clusters += bytes(40 * (per_cluster - len(group)))
        clusters += bytes(32) + bytes(32 * per_cluster)             # next header's MAC, segment MACs
        clusters += b"".join(data for _, _, data in group)
    total = sum(size for size, _, _ in segments) if raw_size is None else raw_size
    prologue = b"AEA1" + profile.to_bytes(3, "little") + b"\0" + len(auth).to_bytes(4, "little") + auth
    file_size = len(prologue) + SIGNATURE_BLOCK + 48 + len(clusters)
    root = (total.to_bytes(8, "little") + file_size.to_bytes(8, "little") + segment_size.to_bytes(4, "little")
            + per_cluster.to_bytes(4, "little") + compression + b"\x02" + bytes(22))
    return prologue + bytes(SIGNATURE_BLOCK) + root + clusters


class ReadSigned(unittest.TestCase):
    def test_reads_an_everyday_small_shortcut(self):
        self.assertEqual(read_signed_plist(container([unpack(LZVN_SAMPLE)])), sample_workflow(6))

    def test_reads_a_larger_shortcut(self):
        self.assertEqual(read_signed_plist(container([unpack(LZFSE_SAMPLE)])), sample_workflow(90))

    def test_reads_an_uncompressed_segment(self):
        raw = archive(plistlib.dumps(sample_workflow(2)))
        self.assertEqual(read_signed_plist(container([stored(raw)])), sample_workflow(2))

    def test_reads_a_container_that_declares_no_compression(self):
        raw = archive(plistlib.dumps(sample_workflow(2)))
        self.assertEqual(read_signed_plist(container([stored(raw)], compression=b"-")), sample_workflow(2))

    def test_joins_segments_that_span_several_clusters(self):
        raw = archive(plistlib.dumps(sample_workflow(40)))
        parts = [stored(raw[i:i + 512]) for i in range(0, len(raw), 512)]
        self.assertGreater(len(parts), 6)
        data = container(parts, segment_size=512, per_cluster=3)
        self.assertEqual(read_signed_plist(data), sample_workflow(40))

    def test_returns_the_exact_plist_bytes(self):
        original = plistlib.dumps(sample_workflow(3), fmt=plistlib.FMT_BINARY)
        self.assertEqual(read_signed(container([stored(archive(original))])), original)


class RefuseBadInput(unittest.TestCase):
    def message(self, data):
        with self.assertRaises(SignedFileError) as caught:
            read_signed_plist(data)
        return str(caught.exception)

    def test_explains_that_an_unsigned_file_is_not_signed(self):
        self.assertIn("not a signed", self.message(plistlib.dumps(sample_workflow(1))))

    def test_explains_that_an_encrypted_container_needs_a_key(self):
        self.assertIn("encrypted", self.message(container([unpack(LZVN_SAMPLE)], profile=1)))

    def test_detects_changed_content(self):
        size, _, data = unpack(LZVN_SAMPLE)
        self.assertIn("damaged", self.message(container([(size, bytes(32), data)])))

    def test_refuses_an_archive_without_a_shortcut(self):
        raw = archive(plistlib.dumps(sample_workflow(1)), name="Notes.txt")
        self.assertIn("no shortcut", self.message(container([stored(raw)])))

    def test_refuses_an_unknown_compression(self):
        self.assertIn("compression", self.message(container([unpack(LZVN_SAMPLE)], compression=b"x")))

    def test_refuses_a_size_that_would_fill_the_memory(self):
        size, digest, data = unpack(LZVN_SAMPLE)
        self.assertIn("large", self.message(container([(1 << 31, digest, data)], raw_size=1 << 40)))

    def test_every_truncated_file_gives_a_clean_error(self):
        whole = container([unpack(LZVN_SAMPLE)], per_cluster=1)
        for length in range(len(whole)):
            with self.subTest(length=length), self.assertRaises(SignedFileError):
                read_signed_plist(whole[:length])

    def test_random_damage_never_gives_a_wrong_shortcut_or_a_crash(self):
        rng = random.Random(20261222)
        for sample, count in ((LZVN_SAMPLE, 6), (LZFSE_SAMPLE, 90)):
            size, digest, data = unpack(sample)
            for _ in range(150):
                broken = bytearray(data)
                for _ in range(rng.randint(1, 4)):
                    broken[rng.randrange(len(broken))] ^= rng.randint(1, BYTES)
                try:
                    result = read_signed_plist(container([(size, digest, bytes(broken))], per_cluster=1))
                except SignedFileError:
                    continue
                self.assertEqual(result, sample_workflow(count))


class ToolsOpenSignedFiles(unittest.TestCase):
    """Shortcuts exported from an iPhone are signed, so every tool must open them."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.signed = self.path("Water Plants.shortcut")
        self.write(self.signed, container([unpack(LZVN_SAMPLE)]))

    def path(self, name):
        return os.path.join(self.folder, name)

    def write(self, path, data):
        with open(path, "wb") as fh:
            fh.write(data)

    def run_tool(self, script, *args):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))

    def test_inspect_lists_the_actions_and_the_name_it_installs_as(self):
        done = self.run_tool("inspect_shortcut.py", self.signed)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("water plant 25", done.stdout)
        self.assertIn("Water Plants (from the file name)", done.stdout)

    def test_lint_checks_the_content(self):
        workflow = sample_workflow(1)
        workflow["WFWorkflowActions"][0]["WFWorkflowActionParameters"]["UUID"] = "not-a-uuid"
        self.write(self.signed, container([stored(archive(plistlib.dumps(workflow)))]))
        done = self.run_tool("validate_shortcut.py", self.signed)
        self.assertEqual(done.returncode, 1)
        self.assertIn("E_BAD_UUID", done.stdout)

    def test_lint_says_whether_the_file_is_signed(self):
        self.assertIn("(signed)", self.run_tool("validate_shortcut.py", self.signed).stdout)
        plain = self.path("Water Plants.unsigned.shortcut")
        self.write(plain, plistlib.dumps(sample_workflow(6)))
        self.assertIn("(not signed yet)", self.run_tool("validate_shortcut.py", plain).stdout)

    def test_extract_writes_an_editable_unsigned_copy(self):
        copy = self.path("Water Plants.unsigned.shortcut")
        done = self.run_tool("inspect_shortcut.py", self.signed, "--extract", copy)
        self.assertEqual(done.returncode, 0, done.stdout)
        with open(copy, "rb") as fh:
            data = fh.read()
        self.assertTrue(data.startswith(b"<?xml"))
        self.assertEqual(plistlib.loads(data), sample_workflow(6))

    def test_extract_keeps_an_existing_file(self):
        copy = self.path("mine.shortcut")
        self.write(copy, b"keep me")
        done = self.run_tool("inspect_shortcut.py", self.signed, "--extract", copy)
        self.assertEqual(done.returncode, 1)
        with open(copy, "rb") as fh:
            self.assertEqual(fh.read(), b"keep me")

    def test_unreadable_files_get_one_plain_sentence(self):
        junk, damaged = self.path("junk.shortcut"), self.path("damaged.shortcut")
        self.write(junk, b"hello")
        self.write(damaged, container([unpack(LZVN_SAMPLE)])[:-40])
        for path, words in ((junk, "not a .shortcut file"), (damaged, "damaged"),
                            (self.path("missing.shortcut"), "not found")):
            for script in ("inspect_shortcut.py", "validate_shortcut.py"):
                with self.subTest(path=path, script=script):
                    done = self.run_tool(script, path)
                    self.assertEqual(done.returncode, 1)
                    self.assertIn(words, done.stdout)
                    self.assertNotIn("Traceback", done.stdout)


class SignedByApple(unittest.TestCase):
    """examples/Open First URL in Clipboard.shortcut: built from the spec beside it and signed on 2026-12-22."""

    def setUp(self):
        self.examples = Path(SKILL) / "examples"
        self.signed = (self.examples / "Open First URL in Clipboard.shortcut").read_bytes()

    def test_it_holds_the_shortcut_that_was_signed(self):
        def steps(plist):
            written = json.dumps(plist["WFWorkflowActions"], sort_keys=True)
            return re.sub(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", "UUID", written)

        spec = json.loads((self.examples / "open-first-url.json").read_text(encoding="utf-8"))
        self.assertEqual(steps(read_signed_plist(self.signed)), steps(build(spec).to_plist()))

    def test_its_icloud_link(self):
        self.assertEqual(icloud_link(self.signed), "https://www.icloud.com/shortcuts/d0655090194b4d8f83da3698e53b4f1d")

    def test_files_without_a_link(self):
        for data in (container([unpack(LZVN_SAMPLE)]), self.signed[:300], b"AEA1", b""):
            self.assertIsNone(icloud_link(data))


if __name__ == "__main__":
    unittest.main()
