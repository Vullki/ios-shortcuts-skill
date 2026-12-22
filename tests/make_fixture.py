#!/usr/bin/env python3
"""Write docs/broken-post-clipboard.shortcut again, from the spec beside it.

    python tests/make_fixture.py

docs/demo-walkthrough.md needs a broken shortcut, and build_shortcut.py refuses to
write one, so this builds it without the check.
"""
from __future__ import annotations

import json
import os
import plistlib

from paths import ROOT
from build_shortcut import build
from shortcut_lib import set_uuid_seed

# The same seed gives the same UUIDs, so writing the file again changes nothing in the repository.
FIXTURE_SEED = "6f2b1c4e-8a3d-4f5b-9c2d-7e1a6b0d4f38"


def broken_shortcut():
    with open(os.path.join(ROOT, "docs", "broken-post-clipboard.json"), encoding="utf-8") as file:
        spec = json.load(file)
    set_uuid_seed(FIXTURE_SEED)
    try:
        return build(spec).to_plist()
    finally:
        set_uuid_seed(None)


if __name__ == "__main__":
    with open(os.path.join(ROOT, "docs", "broken-post-clipboard.shortcut"), "wb") as file:
        plistlib.dump(broken_shortcut(), file, fmt=plistlib.FMT_BINARY)
