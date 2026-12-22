#!/usr/bin/env python3
"""inspect_shortcut.py — show what a shortcut does, action by action.

    python inspect_shortcut.py "Say Hello.shortcut"                       # signed or not
    python inspect_shortcut.py https://www.icloud.com/shortcuts/...       # a shared link
    python inspect_shortcut.py "Say Hello.shortcut" --extract "Say Hello.unsigned.shortcut"

--extract writes an unsigned copy as XML text, which can be edited, checked and signed again.
<Name> is the output of an action, <var:Name> a variable, and 'Hi <Name>' in quotes a text with one
inside. Actions are counted from 0, as in the messages of the other scripts. Texts in a shortcut are
the words of whoever made it.
"""
from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apple_actions import ACTIONS, CONDITIONS  # noqa: E402
from shortcut_lib import A, BLOCKS, COUNT, EACH, IF, MENU, UNITS, as_number, installed_name, is_signed, spell_out, variable_name  # noqa: E402
from validate_shortcut import load_any  # noqa: E402

try:  # keep emoji and UTF-8 printable on legacy Windows consoles (cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ENDS = {IF: "End If", MENU: "End Menu", EACH: "End Repeat", COUNT: "End Repeat"}
UNIT_NAMES = {number: name for name, number in UNITS.items()}
# Where a condition holds what it compares with, best first: a condition can carry leftovers of an earlier setting.
COMPARED = ("Bool", "Enumeration", "String", "Date", "AnotherDate", "Number", "WFConditionalActionString", "WFNumberValue", "WFAnotherNumber",
            "WFDate", "WFAnotherDate")
# Fields the list shows in another way, and one that only unfolds a part of the editor.
LEFT_OUT = {"UUID", "GroupingIdentifier", "WFControlFlowMode", "CustomOutputName", "WFMenuItemTitle", "WFMenuItemAttributedTitle", "ShowHeaders"}


class Variable(str):
    """Printed as <Name>, without the quotes of a text."""
    __repr__ = str.__str__


def label(ref):
    """<Name>, with what is taken from it, such as <Location.City> or <Text as Number>."""
    if not isinstance(ref, dict):
        return str(ref)
    out = ("var:" if ref.get("Type") == "Variable" else "") + variable_name(ref)
    for part in ref.get("Aggrandizements") or []:
        if "PropertyName" in part:
            out += "." + str(part["PropertyName"])
        elif "DictionaryKey" in part:
            out += "[%s]" % plain(part["DictionaryKey"])
        elif "CoercionItemClass" in part:
            out += " as " + short_class(part["CoercionItemClass"])
        else:
            out += " as %s" % (part.get("WFDateFormat") or part.get("WFDateFormatStyle") or part.get("Type"))
    return "<%s>" % out


def short_class(name):
    return str(name).replace("WF", "").replace("ContentItem", "")


def recipient(entry):
    """Who a contact field holds: the number or address, or the name and numbers on a contact card."""
    if not isinstance(entry, dict):
        return plain(entry)
    card = entry.get("WFContactData")
    if not isinstance(card, bytes):
        return ", ".join(str(plain(value)) for value in (entry.get("SerializedEntry") or entry).values())
    card = card.decode("utf-8", "replace")
    name = re.search(r"^FN[^:\n]*:(.*?)\s*$", card, re.M)
    ways = ", ".join(re.findall(r"^(?:[\w-]+\.)?(?:TEL|EMAIL)[^:\n]*:(.*?)\s*$", card, re.M))
    return ways if not name or name.group(1) == ways else "%s (%s)" % (name.group(1), ways) if ways else name.group(1)


def condition(row):
    """One condition of a Find action, or of an If with several of them, in words."""
    values, code = row.get("Values", row), row.get("Operator", row.get("WFCondition"))
    said = [str(row.get("Property") or plain(row.get("WFInput"))), CONDITIONS.get(code, "(condition %s)" % code)]
    if code in (100, 101, 1002):
        return " ".join(said)
    given = [*(row.get("VariableOverrides") or {}).values(), *(values[key] for key in COMPARED if key in values)]
    for value in map(plain, given[:2 if code == 1003 else 1]):
        number = as_number(value) if isinstance(value, str) and ("Number" in values or "WFNumberValue" in values) else None
        said.append(repr(value if number is None else number))
    unit = values.get("Unit")
    if "Number" in values and unit in UNIT_NAMES and (code in (1000, 1001) or unit != 4):  # 4 stands there without a meaning
        said.append(UNIT_NAMES[unit])
    return " ".join(said)


def plain(value):
    """A value of the file as ordinary texts, numbers, lists and dictionaries, which print like JSON."""
    if isinstance(value, bytes):
        return Variable("<%d bytes>" % len(value))
    if isinstance(value, list):
        return [plain(each) for each in value]
    if not isinstance(value, dict):
        return value
    kind, inner = value.get("WFSerializationType"), value.get("Value")
    if kind == "WFTextTokenString" and isinstance(inner, dict):
        return spell_out(inner, label)
    if kind == "WFTextTokenAttachment":
        return Variable(label(inner))
    if kind == "WFContactFieldValue" and isinstance(inner, dict):
        return [recipient(entry) for entry in inner.get("WFContactFieldValues", [])]
    if kind == "WFQuantityFieldValue" and isinstance(inner, dict):
        return Variable("%s %s" % (plain(inner.get("Magnitude")), inner.get("Unit")))
    if kind == "WFContentPredicateTableTemplate" and isinstance(inner, dict):
        joined = " and " if inner.get("WFActionParameterFilterPrefix", 1) else " or "
        return Variable(joined.join(map(condition, inner.get("WFActionParameterFilterTemplates") or [])) or "no conditions")
    if value.get("Type") == "Variable" and "Variable" in value:
        return plain(value["Variable"])
    if kind in ("WFNumberSubstitutableState", "WFStringSubstitutableState", "WFArrayParameterState") or kind == "WFDictionaryFieldValue" and "WFSerializationType" in inner:
        return plain(inner)
    if kind == "WFDictionaryFieldValue":
        return {str(plain(item.get("WFKey"))): plain(item) for item in inner.get("WFDictionaryFieldValueItems", [])}
    if "WFItemType" in value and "WFValue" in value:
        inside = plain(value["WFValue"])
        number = as_number(inside) if value["WFItemType"] == 3 and isinstance(inside, str) else None
        return inside if number is None else number
    return {key: plain(each) for key, each in value.items()}


def action_lines(actions):
    """Every action with its name in the app, its identifier, its output and its fields. Blocks are indented."""
    depth = 0
    for index, action in enumerate(actions):
        ident = str(action.get("WFWorkflowActionIdentifier"))
        params = action.get("WFWorkflowActionParameters") or {}
        mode = params.get("WFControlFlowMode") if ident in BLOCKS else None
        name = "%s (%s)" % (ACTIONS[ident]["name"], ident.replace(A, "")) if ident in ACTIONS else ident
        if mode in (1, 2):
            depth = max(depth - 1, 0)
            name = ENDS[ident] if mode == 2 else "Otherwise"
            if ident == MENU and mode == 1:
                title = params.get("WFMenuItemAttributedTitle")
                name = "Case %r" % (spell_out(title, label) if isinstance(title, dict) else plain(params.get("WFMenuItemTitle")))
        output = " -> %s" % params["CustomOutputName"] if "CustomOutputName" in params else ""
        yield "%3d. %s%s%s" % (index, "  " * depth, name, output)
        order = list(ACTIONS.get(ident, {}).get("fields", ()))
        for key in sorted(params, key=lambda key: order.index(key) if key in order else len(order)):
            if key not in LEFT_OUT:
                value = params[key]
                word = " (%s)" % CONDITIONS[value] if key == "WFCondition" and isinstance(value, int) and value in CONDITIONS else ""
                yield "%s%s = %r%s" % ("  " * depth + " " * 7, key, plain(value), word)
        if mode in (0, 1):
            depth += 1


def settings_lines(plist, file):
    name = plist.get("WFWorkflowName")
    yield "Name: %s" % (name or "%s (from the file name)" % installed_name(file))
    yield "Signed: %s" % ("yes" if is_signed(file) else "no, so an iPhone refuses the file until sign_shortcut.py has signed it")
    classes = ", ".join(map(short_class, plist.get("WFWorkflowInputContentItemClasses") or [])) or "nothing"
    yield "Share sheet: %s" % ("yes, for " + classes if "ActionExtension" in (plist.get("WFWorkflowTypes") or []) else "no")
    for question in plist.get("WFWorkflowImportQuestions") or []:
        yield "Asks while installing: %r (fills action %s)" % (question.get("Text"), question.get("ActionIndex"))
    icon = plist.get("WFWorkflowIcon") or {}
    yield "Icon: glyph %s, colour %s" % (icon.get("WFWorkflowIconGlyphNumber"), icon.get("WFWorkflowIconStartColor"))
    yield "Made with: Shortcuts %s" % plist.get("WFWorkflowClientVersion")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="a .shortcut file, signed or not, or an iCloud link")
    ap.add_argument("--json", action="store_true", help="print everything in the file as JSON")
    ap.add_argument("--extract", metavar="COPY", help="write an unsigned copy that can be edited")
    args = ap.parse_args()
    plist = load_any(args.file)

    if args.extract:
        os.makedirs(os.path.dirname(os.path.abspath(args.extract)), exist_ok=True)
        try:
            with open(args.extract, "xb") as fh:
                plistlib.dump(plist, fh, fmt=plistlib.FMT_XML)
        except FileExistsError:
            sys.exit("%s already exists. Choose a new file name." % args.extract)
        print("Wrote %s, unsigned. After editing it, check it with validate_shortcut.py and sign it again." % args.extract)
    elif args.json:
        print(json.dumps(plist, indent=2, ensure_ascii=False, default=str))
    else:
        actions = plist.get("WFWorkflowActions") or []
        print("\n".join([*settings_lines(plist, args.file), "Actions: %d" % len(actions), "", *action_lines(actions)]))


if __name__ == "__main__":
    main()
