#!/usr/bin/env python3
"""find_action.py — look up a Shortcuts action: its identifier, its fields, and what each field takes.

Usage:
    python find_action.py quick look          # by its name in the app, or by what it does: scan a qr code
    python find_action.py text.split          # by its identifier
    python find_action.py --all               # one line for every action

Write the fields into a build spec exactly as shown:
    {"do": "raw", "identifier": "<identifier>", "parameters": {"<field>": <what it takes>}, "as": "result"}
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apple_actions import ACTIONS, TAKES, search  # noqa: E402

try:  # keep UTF-8 printable on legacy Windows consoles (cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DETAILED = 3  # the best matches are shown with their fields, the rest by name


def limits(action):
    notes = [note for flag, note in (("mac", "Mac only"), ("ai", "needs Apple Intelligence")) if action.get(flag)]
    if action.get("os"):
        notes.append("iOS %d or later" % action["os"])
    if action.get("app"):
        notes.append("needs %s" % action["app"])
    return "  (%s)" % ", ".join(notes) if notes else ""


def describe(identifier):
    action = ACTIONS[identifier]
    lines = ["%s: %s%s" % (action["name"], identifier, limits(action))]
    for key, (label, kind) in action["fields"].items():
        takes = action.get("hints", {}).get(key) or ("one of: %s" % ", ".join(kind) if isinstance(kind, list) else TAKES[kind])
        required = " (required)" if key in action.get("needs", []) else ""
        lines.append("  %s%s  %s" % (key, required, "%s: %s" % (label, takes) if label else takes))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words", nargs="*", help="the action's name in the app, part of it, or its identifier")
    ap.add_argument("--all", action="store_true", help="list every action, one per line")
    args = ap.parse_args()
    if args.all:
        for identifier, action in sorted(ACTIONS.items(), key=lambda item: item[1]["name"].lower()):
            if not action.get("old"):
                print("%s: %s%s" % (action["name"], identifier, limits(action)))
        return 0
    if not args.words:
        ap.error("say what the action does, for example: find_action.py quick look")
    found = search(" ".join(args.words))
    if not found:
        print("No built-in action fits %r. Try one word of its name in the Shortcuts app, or --all for the whole list."
              % " ".join(args.words))
        return 1
    print("\n\n".join(describe(identifier) for identifier in found[:DETAILED]))
    if found[DETAILED:]:
        print("\nAlso: " + "; ".join("%s (%s)" % (ACTIONS[i]["name"], i.replace("is.workflow.actions.", ""))
                                     for i in found[DETAILED:]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
