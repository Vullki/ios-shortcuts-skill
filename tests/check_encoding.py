#!/usr/bin/env python3
"""Check that every text file is clean UTF-8 with LF line endings. test_docs.py runs this too.

    python tests/check_encoding.py

It is here because version 1.0.1 shipped a README that was read as Windows-1252 and
written back as UTF-8. Such a file looks fine in every other test, but GitHub shows
wrong characters instead of dashes.

How it is found: turn the text into Windows-1252 bytes and read those as UTF-8. When
that works and gives another text, the file was encoded twice. Normal text fails it.
"""
from __future__ import annotations

import os
import sys

from paths import ROOT

TEXT_EXTENSIONS = {".md", ".py", ".json", ".yml", ".yaml", ".txt", ".svg", ".plist"}
REPLACEMENT = "\ufffd"
BOM = b"\xef\xbb\xbf"


def is_double_encoded(text: str) -> bool:
    """True if text looks like UTF-8 bytes that were decoded as cp1252."""
    try:
        raw = text.encode("cp1252")
    except UnicodeEncodeError:
        return False
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return decoded != text


def check(path: str, rel: str) -> list:
    problems = []
    with open(path, "rb") as fh:
        raw = fh.read()
    if raw.startswith(BOM):
        problems.append("%s: has a UTF-8 BOM" % rel)
        return problems
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        problems.append("%s: not valid UTF-8 (%s)" % (rel, exc))
        return problems
    if REPLACEMENT in text:
        problems.append("%s: contains U+FFFD (replacement character)" % rel)
    if is_double_encoded(text):
        problems.append("%s: text is double-encoded (UTF-8 read as cp1252 and written back)" % rel)
    if b"\r\n" in raw:
        problems.append("%s: contains CRLF line endings" % rel)
    return problems


def find_problems():
    problems = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__", "output")]
        for name in sorted(filenames):
            if os.path.splitext(name)[1].lower() in TEXT_EXTENSIONS:
                path = os.path.join(dirpath, name)
                problems.extend(check(path, os.path.relpath(path, ROOT)))
    return problems


if __name__ == "__main__":
    found = find_problems()
    print("\n".join(found) or "Every text file is clean UTF-8 with LF line endings.")
    sys.exit(bool(found))
