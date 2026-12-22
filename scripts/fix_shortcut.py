#!/usr/bin/env python3
"""fix_shortcut.py — make the repairs that can only be made one way.

    python fix_shortcut.py "Broken.shortcut" -o "Repaired.unsigned.shortcut"

It repairs:
  * a math sign Shortcuts does not know: "/" and "*" become "÷" and "×"
  * a number written as text in a field that only takes numbers: "1.5" becomes 1.5
  * a variable that is wrapped twice inside a text
  * the one variable in a text that sits in the wrong place
  * a missing icon colour

Every other error needs a decision, so it is left to you: change the spec and build
again. The repaired file is written only when no error is left. It is unsigned, even
when the file you started from was signed.

Exit codes: 0 written, 1 nothing written because errors are left.
"""
from __future__ import annotations

import argparse
import copy
import os
import plistlib
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import validate_shortcut as lint  # noqa: E402
from apple_actions import field_kind  # noqa: E402
from shortcut_lib import A, DEFAULT_ICON  # noqa: E402

try:  # keep UTF-8 printable on legacy Windows consoles (cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

SIGNS = {"/": "÷", "*": "×"}


def fix(plist):
    """A repaired copy of a shortcut. The original stays as it is."""
    fixed = copy.deepcopy(plist)
    for action in fixed.get("WFWorkflowActions") or []:
        params = action.get("WFWorkflowActionParameters") if isinstance(action, dict) else None
        if not isinstance(params, dict):
            continue
        ident = action.get("WFWorkflowActionIdentifier")
        for key, value in params.items():
            if not isinstance(value, str):
                continue
            if ident == A + "math" and key == "WFMathOperation":
                params[key] = SIGNS.get(value, value)
            elif field_kind(ident, key) == "bare number" and re.fullmatch(r"-?\d+(\.\d+)?", value):
                params[key] = float(value) if "." in value else int(value)
        for _, token in lint.token_strings(params):
            fix_variables(token.get("Value"))
    icon = fixed.get("WFWorkflowIcon")
    if isinstance(icon, dict):
        icon.setdefault("WFWorkflowIconStartColor", DEFAULT_ICON["WFWorkflowIconStartColor"])
    return fixed


def fix_variables(value):
    """Unwrap the variables of a text and move the one that is misplaced, if there is only one place left for it.

    A variable that sits on a placeholder stays there. They are never paired up by order: a file can list
    its variables in any order, so a guess would silently swap two values.
    """
    ranges = value.get("attachmentsByRange") if isinstance(value, dict) else None
    if not isinstance(ranges, dict) or not isinstance(value.get("string"), str):
        return
    for key, ref in ranges.items():
        if isinstance(ref, dict) and "WFSerializationType" in ref and isinstance(ref.get("Value"), dict):
            ranges[key] = ref["Value"]
    places = lint.placeholder_offsets(value["string"])
    placed, misplaced = {}, []
    for key, ref in ranges.items():
        match = lint.RANGE_RE.fullmatch(key)
        offset = int(match.group(1)) if match else None
        if offset in placed:
            return
        if offset in places:
            placed[offset] = ref
        else:
            misplaced.append(ref)
    free = [offset for offset in places if offset not in placed]
    if len(misplaced) == len(free) <= 1:
        placed.update(zip(free, misplaced))
        value["attachmentsByRange"] = {"{%d, 1}" % offset: ref for offset, ref in placed.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="a .shortcut file, signed or not, or an iCloud link")
    ap.add_argument("-o", "--output", required=True, help="where to write the repaired shortcut")
    ap.add_argument("--target", choices=["ios", "macos", "both"], default="ios", help="ios covers iPhone and iPad (default)")
    ap.add_argument("--min-os", type=int, help="oldest OS version the shortcut has to run on, such as 18")
    args = ap.parse_args()

    plist = lint.load_any(args.file)
    fixed = fix(plist)
    targets = ["ios", "macos"] if args.target == "both" else [args.target]
    before, left = ([error for target in targets for error in lint.validate(each, target, args.min_os).by("error")]
                    for each in (plist, fixed))
    if left:
        print("Nothing written. %d of %d error(s) repaired; these need a decision:" % (len(before) - len(left), len(before)))
        for error in left:
            print("  " + lint.describe(error))
        return 1
    with open(args.output, "wb") as file:
        plistlib.dump(fixed, file, fmt=plistlib.FMT_BINARY)
    print("Wrote %s, unsigned. %d error(s) repaired, none left." % (args.output, len(before)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
