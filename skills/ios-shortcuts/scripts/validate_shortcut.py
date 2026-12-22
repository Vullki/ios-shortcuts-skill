#!/usr/bin/env python3
"""validate_shortcut.py — find what would break on the iPhone before the shortcut gets there.

    python validate_shortcut.py "Say Hello.shortcut"                 # for iPhone and iPad
    python validate_shortcut.py "Say Hello.shortcut" --target both   # for iPhone, then for Mac
    python validate_shortcut.py "Say Hello.shortcut" --min-os 18     # has to run on iOS 18 too

An error means part of the shortcut will not work on the device. A warning is worth
a look. references/lint-rules.md explains every code. Signed files and iCloud links
work too.

Exit codes: 0 no errors, 1 errors (or warnings, with --fail-on-warning).
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apple_actions import ACTIONS, CONDITIONS, closest, condition_code, field_kind  # noqa: E402
from shortcut_lib import (  # noqa: E402
    A, BLOCKS, BRACES_BELONG, COUNT, EACH, IF, LOOP_VARIABLE, MENU, PLACEHOLDER, UUID_RE, ShortcutFileError,
    has_old_format, is_number, is_signed, load_shortcut, references, utf16_len)

try:  # keep UTF-8 printable on legacy Windows consoles (cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

MADE_UP_UUID_RE = re.compile(r"(.)\1{7}-(.)\2{3}-(.)\3{3}-(.)\4{3}-(.)\5{11}")
RANGE_RE = re.compile(r"\{(\d+), (\d+)\}")
NAME_IN_BRACES_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")

# Fields any action may carry.
COMMON_FIELDS = {"UUID", "CustomOutputName", "GroupingIdentifier", "WFControlFlowMode", "ShowWhenRun", "AppIntentDescriptor"}
NEWEST_OS = 27  # an action that needs this version gets a warning; for older ones, --min-os says what counts

# People empty a variable by setting it without an input.
MAY_LACK_INPUT = {A + "setvariable", A + "appendvariable"}
# An older field that does the job of a required one.
STANDS_IN_FOR = {"WFWorkflow": "WFWorkflowName"}

# Kind of field -> the shapes of value (see shape()) that exports from an iPhone hold there.
TEXT = {"text", "text with variables", "text of one variable"}
HOLDS = {
    "text": TEXT, "date": TEXT, "text or variable": TEXT | {"a variable"},
    "variable": {"a variable"},
    "number": {"a number", "a variable", "text of one variable", "an amount"},
    "bare number": {"a number", "a variable", "text of one variable"},
    "number or text": {"a number", "text", "a variable", "text of one variable"},
    "switch": {"true or false", "a number", "a variable"},
    "dictionary": {"a dictionary"}, "list": {"a list"}, "quantity": {"an amount"},
    "contacts": {"contacts", "a variable"},
    "place": {"an object", "a variable", "text of one variable"},
    "shortcut": {"an object", "a variable"}, "app": {"an object", "a variable", "a list"},
    "unit": {"an object", "a variable"}, "plain text": {"text"},
    "choice": {"text", "a variable", "an object", "a number", "true or false"},
}
# Apple's code drops any other shape from these kinds of field, so the field arrives empty.
STRICT = {"variable", "bare number", "switch", "dictionary", "contacts", "unit", "plain text", "choice"}
STRICT_PAIRS = {("text", "a variable"), ("number", "text with variables"), ("number or text", "text with variables")}
REMEDY = {
    "text": "Write text that contains the variable (WFTextTokenString).",
    "date": "Write text that contains the variable (WFTextTokenString).",
    "variable": "Put the text in a Text action first, then use the output of that action here.",
    "number": "Write the number without quotes, or use a variable.",
    "bare number": "Write the number without quotes, or use a variable.",
    "number or text": "Write only the number, or only a variable.",
    "switch": "Write true or false without quotes.",
    "dictionary": "Write it as a WFDictionaryFieldValue.",
    "contacts": "Write it as a WFContactFieldValue.",
    "unit": 'Write it as {"WFNSUnitSymbol": "km", "WFNSUnitType": "Length"}.',
    "choice": "Write plain text, or only a variable (WFTextTokenAttachment).",
    "plain text": "This field cannot hold variables.",
}

# Condition codes that need something to compare with -> the fields that can hold it (any one group is enough).
COMPARE_WITH = {
    **dict.fromkeys((0, 1, 2, 3), (("WFNumberValue",), ("WFDate",), ("WFMeasurement",))),
    **dict.fromkeys((8, 9, 99, 999), (("WFConditionalActionString",),)),
    **dict.fromkeys((1000, 1001), (("WFDuration",),)),
    1003: (("WFNumberValue", "WFAnotherNumber"), ("WFDate", "WFAnotherDate")),
}
COMPARISONS = ("WFConditionalActionString", "WFNumberValue", "WFDate", "WFEnumeration", "WFMeasurement")

# Actions that only pass a value on. A shortcut that ends on one shows nothing.
SHOWS_NOTHING = {A + name for name in (
    "gettext number number.random math round calculateexpression statistics count list dictionary date adjustdate "
    "format.date format.number gettimebetweendates getclipboard getvariable setvariable appendvariable getvalueforkey "
    "setvalueforkey getitemfromlist getitemname getitemtype text.split text.combine text.replace text.changecase "
    "text.match text.match.getgroup detect.text detect.link detect.number detect.date detect.dictionary url urlencode "
    "base64encode hash getwebpagecontents getcurrentlocation getdevicedetails").split()}

WORKFLOW_TYPES = {
    "ActionExtension", "WFWorkflowTypeShowInSearch", "WFWorkflowTypeReceivesInputFromSearch", "ReceivesOnScreenContent",
    "Watch", "WatchKit", "NCWidget", "MenuBar", "QuickActions", "Sleep"}
INPUT_CLASSES = {"WF%sContentItem" % name for name in (
    "App AppStoreApp Article AVAsset Contact Date DCMapsLink EmailAddress Folder GenericFile Image iTunesProduct "
    "Location PDF PhoneNumber PhotoMedia RichText SafariWebPage String URL").split()}


class Findings:
    """What the check found: a list of errors, warnings and notes, each with a stable code."""

    def __init__(self):
        self.items = []

    def _add(self, severity, code, message, index=None, ident=None):
        self.items.append({"severity": severity, "code": code, "message": message,
                           "actionIndex": index, "actionId": ident})

    def error(self, code, message, index=None, ident=None):
        self._add("error", code, message, index, ident)

    def warn(self, code, message, index=None, ident=None):
        self._add("warning", code, message, index, ident)

    def note(self, code, message, index=None, ident=None):
        self._add("info", code, message, index, ident)

    def by(self, severity):
        return [f for f in self.items if f["severity"] == severity]

    def codes(self, severity=None):
        return [f["code"] for f in self.items if severity is None or f["severity"] == severity]


# --- reading values ----------------------------------------------------------

def shape(value):
    """What a field holds, in words."""
    if isinstance(value, bool):
        return "true or false"
    if is_number(value):
        return "a number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "a list"
    kind = value.get("WFSerializationType") if isinstance(value, dict) else None
    if kind == "WFTextTokenString":
        return "text of one variable" if text_of(value) == PLACEHOLDER else "text with variables"
    return {"WFTextTokenAttachment": "a variable", "WFDictionaryFieldValue": "a dictionary",
            "WFContactFieldValue": "contacts", "WFQuantityFieldValue": "an amount"}.get(kind, "an object")


def text_of(value):
    """The characters of a text field, or None when it holds something else."""
    if isinstance(value, dict) and value.get("WFSerializationType") == "WFTextTokenString":
        value = value["Value"].get("string") if isinstance(value.get("Value"), dict) else None
    return value if isinstance(value, str) else None


def token_strings(value, path=""):
    """Every text with variables inside a value, with the path that leads to it."""
    if isinstance(value, dict):
        if value.get("WFSerializationType") == "WFTextTokenString":
            yield path, value
            return
        for key, inner in value.items():
            yield from token_strings(inner, "%s.%s" % (path, key) if path else key)
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            yield from token_strings(inner, "%s[%d]" % (path, n))


def placeholder_offsets(text):
    """Where the variables sit in a text, counted the way iOS counts (UTF-16: an emoji is 2)."""
    return [utf16_len(text[:n]) for n, char in enumerate(text) if char == PLACEHOLDER]


def name_of(ident):
    return (ACTIONS.get(ident) or {}).get("name") or ident


# --- the checks --------------------------------------------------------------

def validate(plist, target="ios", min_os=None):
    """Check a shortcut for a target ('ios' or 'macos') and, if given, the oldest OS version it has to run on."""
    f = Findings()
    if not isinstance(plist, dict):
        f.error("E_ROOT", "This is not a shortcut: the file holds no dictionary.")
        return f
    if not isinstance(plist.get("WFWorkflowActions"), list):
        f.error("E_NO_ACTIONS", "This is not a shortcut: it has no WFWorkflowActions list.")
        return f
    check_root(f, plist)
    actions = list(readable_actions(f, plist["WFWorkflowActions"]))
    old = has_old_format(plist)
    checks_device = any(ident == A + "getdevicedetails" or any(ref["Type"] == "DeviceDetails" for ref in references(params))
                        for _, ident, params in actions)
    for index, ident, params in actions:
        check_platform(f, index, ident, target, min_os, checks_device)
        if ident in ACTIONS and not old:
            check_fields(f, index, ident, params)
            if ident == IF and params.get("WFControlFlowMode") == 0:
                check_condition(f, index, ident, params)
        check_texts(f, index, ident, params)
    check_blocks(f, actions)
    check_references(f, actions, old)
    check_input(f, plist, actions)
    check_questions(f, plist, actions)
    check_ending(f, actions)
    return f


def check_root(f, plist):
    if not plist["WFWorkflowActions"]:
        f.warn("W_EMPTY", "The shortcut has no actions, so it does nothing.")
    if not plist.get("WFWorkflowClientVersion"):
        f.warn("W_NO_CLIENT_VERSION", "WFWorkflowClientVersion is missing, so iOS cannot tell which app version wrote the file.")
    icon = plist.get("WFWorkflowIcon")
    if not isinstance(icon, dict):
        f.warn("W_NO_ICON", "WFWorkflowIcon is missing, so the shortcut gets a plain icon.")
    else:
        for key, code in (("WFWorkflowIconGlyphNumber", "W_ICON_GLYPH"), ("WFWorkflowIconStartColor", "W_ICON_COLOR")):
            if not is_number(icon.get(key)):
                f.warn(code, "WFWorkflowIcon has no %s number, so iOS picks one." % key)
        unknown = sorted(k for k in icon if not str(k).startswith("WFWorkflowIcon"))
        if unknown:
            f.warn("W_ICON_KEYS", "WFWorkflowIcon holds %s, which iOS ignores. Its keys are WFWorkflowIconGlyphNumber and "
                                  "WFWorkflowIconStartColor." % listed(unknown))
    for key, known in (("WFWorkflowTypes", WORKFLOW_TYPES), ("WFWorkflowInputContentItemClasses", INPUT_CLASSES)):
        values = plist.get(key, [])
        if not isinstance(values, list):
            f.warn("W_ROOT_LIST", "%s has to be a list." % key)
            continue
        for value in values:
            if value not in known:
                f.warn("W_UNKNOWN_TYPE", "%s holds %r, which no shortcut from the app uses.%s" % (key, value, did_you_mean(value, known)))


def readable_actions(f, actions):
    for index, action in enumerate(actions):
        if not isinstance(action, dict):
            f.error("E_BAD_ACTION", "This action is not a dictionary.", index)
            continue
        ident, params = action.get("WFWorkflowActionIdentifier"), action.get("WFWorkflowActionParameters", {})
        if not isinstance(ident, str) or not ident:
            f.error("E_NO_IDENTIFIER", "This action has no WFWorkflowActionIdentifier.", index)
        elif not isinstance(params, dict):
            f.error("E_BAD_PARAMS", "WFWorkflowActionParameters is not a dictionary.", index, ident)
        else:
            yield index, ident, params


def check_platform(f, index, ident, target, min_os, checks_device):
    action = ACTIONS.get(ident)
    if action is None:
        if ident.startswith(A):
            real = closest(ident)
            f.error("E_UNKNOWN_ACTION", "Shortcuts has no such action. %s" % (
                "Did you mean %s (%s)?" % (real, name_of(real)) if real else "Look for the right one with find_action.py."), index, ident)
        else:
            f.note("I_APP_ACTION", "This action comes with an app or a part of the system that the device needs to have. "
                                   "Its fields are not checked here.", index, ident)
        return
    if action.get("mac") and target == "ios":
        if checks_device:
            f.warn("W_MACOS_ONLY", "This action only works on a Mac. Make sure the device check keeps the iPhone away from it.", index, ident)
        else:
            f.error("E_MACOS_ONLY", "This action only works on a Mac; on iPhone and iPad the shortcut stops here.", index, ident)
    needs = "This action needs iOS, iPadOS or macOS %s or later." % action.get("os")
    if min_os is None and action.get("os") == NEWEST_OS:  # older versions of the system are rare enough by now
        f.warn("W_NEWER_ACTION", needs, index, ident)
    elif min_os is not None and min_os < action.get("os", 0):
        f.error("E_NEWER_ACTION", "%s The shortcut has to run on version %d." % (needs, min_os), index, ident)
    if action.get("ai"):
        f.warn("W_AI_DEVICE", "This action needs Apple Intelligence turned on: version %d or later, on an iPhone 15 Pro or later, or an "
                              "iPad or Mac with M1 or later." % action["os"], index, ident)


def check_fields(f, index, ident, params):
    action, name = ACTIONS[ident], name_of(ident)
    fields = action["fields"]
    unknown = [k for k in params if not (k in fields or k in COMMON_FIELDS or k in action.get("also", ())
                                         or k.startswith(("Show-", "IntentApp")))]
    needs = action.get("needs", []) if params.get("WFControlFlowMode") in (None, 0) else []
    missing, unfilled = ([k for k in keys if k not in params and STANDS_IN_FOR.get(k) not in params] for keys in (needs, action.get("wants", [])))
    if (missing or unfilled) and unknown:
        f.error("E_INPUT_KEY", "%s has no field %s, and its %s is missing, so the action arrives empty."
                % (name, listed(unknown), listed(missing or unfilled)), index, ident)
    elif missing == ["WFInput"] and ident in MAY_LACK_INPUT:
        f.warn("W_NO_INPUT", "%s has no input, so it stores nothing." % name, index, ident)
    elif missing:
        f.error("E_MISSING_FIELD", "%s needs %s." % (name, listed(missing)), index, ident)
    elif unfilled:
        f.warn("W_MISSING_FIELD", "%s has no %s, which shortcuts made in the app nearly always fill." % (name, listed(unfilled)), index, ident)
    else:
        for key in unknown:
            f.warn("W_UNKNOWN_FIELD", "%s has no field %r, so iOS ignores it.%s" % (name, key, did_you_mean(key, fields)), index, ident)
    for key, value in params.items():
        kind = field_kind(ident, key)
        if kind is None:
            continue
        text = text_of(value)
        if kind == "place" and text is not None and not text.strip():
            f.error("E_EMPTY_LOCATION", "%r is blank. Give it a variable that holds a location." % key, index, ident)
        elif isinstance(kind, list):
            check_choice(f, index, ident, key, value, kind)
        elif shape(value) not in HOLDS.get(kind, {shape(value)}):
            check_shape(f, index, ident, key, shape(value), kind)
        elif text == "" and key in needs:
            f.warn("W_EMPTY_FIELD", "%r is empty." % key, index, ident)
        left = NAME_IN_BRACES_RE.search(text) if text and key not in BRACES_BELONG else None
        if left:
            f.warn("W_LITERAL_PLACEHOLDER", "%r shows the characters %s, not the value of a variable." % (key, left.group()), index, ident)


def listed(words):
    return " and ".join(map(repr, words))


def did_you_mean(word, known):
    near = difflib.get_close_matches(str(word), known, n=1)
    return " Did you mean %r?" % near[0] if near else ""


def check_choice(f, index, ident, key, value, choices):
    if ident == A + "math" and value in ("*", "/"):
        f.error("E_MATH_OP", "Shortcuts does not know the sign %r and adds instead. Write %r." % (value, {"*": "×", "/": "÷"}[value]),
                index, ident)
    elif isinstance(value, str) and value not in choices:
        f.warn("W_UNKNOWN_CHOICE", "%r is not a choice the app offers for %r. It offers: %s." % (value, key, ", ".join(choices)), index, ident)


def check_shape(f, index, ident, key, found, kind):
    takes = {"bare number": "a number", "number": "a number", "number or text": "a number", "variable": "a variable",
             "text or variable": "text", "switch": "true or false", "quantity": "an amount", "unit": "a unit",
             "choice": "plain text or a variable"}.get(kind, kind)
    if kind in STRICT or (kind, found) in STRICT_PAIRS:
        f.error("E_FIELD_SHAPE", "%r holds %s but takes %s, so it is empty on the device. %s" % (key, found, takes, REMEDY[kind]),
                index, ident)
    else:
        f.warn("W_FIELD_SHAPE", "%r holds %s but takes %s. No shortcut from the app looks like this, so iOS may ignore it. %s"
               % (key, found, takes, REMEDY.get(kind, "Look the field up with find_action.py.")), index, ident)


def check_condition(f, index, ident, params):
    if "WFConditions" in params:  # several conditions in one If: the app writes them in a shape of their own
        return
    subject, code = params.get("WFInput"), params.get("WFCondition")
    if not subject:
        f.error("E_COND_NO_INPUT", "This If has no input (WFInput), so there is nothing to test.", index, ident)
    elif not (isinstance(subject, dict) and subject.get("Type") == "Variable" and isinstance(subject.get("Variable"), dict)):
        f.error("E_COND_INPUT", 'WFInput of an If has to be {"Type": "Variable", "Variable": <the variable>}. Without that wrapper the '
                                'If has no input.', index, ident)
    if not isinstance(code, int) or isinstance(code, bool):
        number = condition_code(code) if isinstance(code, str) else None
        f.error("E_COND_CODE", "WFCondition has to be a number%s." % (
            ", and %r is %d" % (code, number) if number is not None else ", for example 100 (has any value)"), index, ident)
    elif code not in CONDITIONS:
        f.warn("W_UNKNOWN_CONDITION", "WFCondition %d is not a comparison this check knows." % code, index, ident)
    elif code in COMPARE_WITH and not any(all(k in params for k in group) for group in COMPARE_WITH[code]):
        f.error("E_COND_LITERAL", "This If checks \"%s\", but the value to compare with is missing: %s."
                % (CONDITIONS[code], " or ".join(" with ".join(group) for group in COMPARE_WITH[code])), index, ident)
    elif code in (4, 5) and not any(k in params for k in COMPARISONS):
        f.warn("W_COND_NO_VALUE", "This If checks \"%s\", but nothing is given to compare with. "
                                  "\"Is empty\" is 101 and \"is not empty\" is 100." % CONDITIONS[code], index, ident)


def check_texts(f, index, ident, params):
    for path, token in token_strings(params):
        value = token.get("Value")
        text = value.get("string") if isinstance(value, dict) else None
        ranges = (value.get("attachmentsByRange") or {}) if isinstance(value, dict) else None
        if not isinstance(text, str) or not isinstance(ranges, dict):
            f.error("E_TOKEN_RANGE", "The text in %s has no readable string and attachmentsByRange." % path, index, ident)
            continue
        expected = {"{%d, 1}" % offset for offset in placeholder_offsets(text)}
        if set(ranges) != expected:
            f.error("E_TOKEN_RANGE", "The text in %s has its variables at %s, but attachmentsByRange lists %s."
                    % (path, ", ".join(sorted(expected)) or "no place", ", ".join(sorted(ranges)) or "none"), index, ident)
        if any(isinstance(ref, dict) and "WFSerializationType" in ref for ref in ranges.values()):
            f.error("E_TOKEN_NESTED", "A variable in the text in %s is wrapped twice. attachmentsByRange takes the bare "
                                      "{\"Type\": …} dictionary." % path, index, ident)


def check_blocks(f, actions):
    """Blocks (If, menu, repeat) have to open, branch and close in order, one inside the other."""
    opened = []
    for index, ident, params in actions:
        if ident not in BLOCKS:
            continue
        mode, group = params.get("WFControlFlowMode"), params.get("GroupingIdentifier")
        if not is_number(mode) or mode not in (0, 1, 2):
            f.error("E_MODE_TYPE", "WFControlFlowMode is %r. It has to be the number 0 (opens the block), 1 (Otherwise or a menu case) "
                                   "or 2 (closes it)." % (mode,), index, ident)
            continue
        if not isinstance(group, str) or not group:
            f.error("E_GROUPING_ID", "This block has no GroupingIdentifier to tie its parts together.", index, ident)
            continue
        if mode == 0:
            opened.append({"group": group, "index": index, "ident": ident, "items": params.get("WFMenuItems"), "cases": []})
            continue
        block = next((b for b in reversed(opened) if b["group"] == group), None)
        if block is None:
            f.error("E_ORPHAN_BRANCH" if mode == 1 else "E_ORPHAN_END", "This %s a block that was never opened."
                    % ("is the middle of" if mode == 1 else "closes"), index, ident)
            continue
        if block is not opened[-1]:
            f.error("E_GROUP_NESTING", "The block opened at action[%d] is still open. Close the inner block first."
                    % opened[-1]["index"], index, ident)
        if block["ident"] != ident:
            f.error("E_GROUP_ID_MISMATCH", "This belongs to the block opened at action[%d], which is a %s."
                    % (block["index"], name_of(block["ident"])), index, ident)
        if mode == 1:
            block["cases"].append(params.get("WFMenuItemTitle"))
        else:
            opened.remove(block)
            check_menu(f, block)
    for block in opened:
        f.error("E_UNCLOSED_GROUP", "This block is never closed. Add its end action with the same GroupingIdentifier.",
                block["index"], block["ident"])


def check_menu(f, block):
    items = block["items"] if block["ident"] == MENU and isinstance(block["items"], list) else []
    for item in items:
        if isinstance(item, str) and item not in block["cases"]:
            f.error("E_MENU_ITEM_NO_CASE", "The menu shows %r, but no case has exactly that title, so choosing it does nothing." % item,
                    block["index"], block["ident"])
    if items and all(isinstance(item, str) for item in items):
        for title in block["cases"]:
            if title not in items:
                f.warn("W_MENU_CASE_UNUSED", "The menu has a case %r that it never shows." % title, block["index"], block["ident"])


def check_references(f, actions, old):
    makers, names = {}, set()
    for index, ident, params in actions:
        uuid = params.get("UUID")
        if ident in (A + "setvariable", A + "appendvariable"):
            names.add(params.get("WFVariableName"))
        if uuid is None:
            continue
        if not isinstance(uuid, str) or not UUID_RE.fullmatch(uuid):
            f.error("E_BAD_UUID", "UUID %r is not a UUID, so the output of this action cannot be used safely." % (uuid,), index, ident)
            continue
        if MADE_UP_UUID_RE.fullmatch(uuid):
            f.warn("W_PLACEHOLDER_UUID", "UUID %s looks made up. Generate a real one." % uuid, index, ident)
        makers.setdefault(uuid.upper(), []).append((index, ident, params))
    used, unset, depth = set(), set(), 0
    for index, ident, params in actions:
        mode = params.get("WFControlFlowMode")
        if ident in (EACH, COUNT) and mode == 2:
            depth -= 1
        for ref in references(params):
            if ref["Type"] == "ActionOutput":
                uuid = str(ref.get("OutputUUID")).upper()
                used.add(uuid)
                check_output(f, index, ident, ref, makers.get(uuid))
            elif ref["Type"] == "Variable" and not old and ref["VariableName"] not in names | unset:
                name = str(ref["VariableName"])
                loop = LOOP_VARIABLE.fullmatch(name)
                if not loop:
                    unset.add(name)
                    f.warn("W_UNSET_VARIABLE", "The variable %r is used here, but no Set Variable action fills it." % name, index, ident)
                elif depth < int(loop.group(1) or 1):
                    f.warn("W_LOOP_VARIABLE", "%r only has a value inside %s." % (
                        name, "%s loops, one inside the other" % loop.group(1) if loop.group(1) else "a loop"), index, ident)
        if ident in (EACH, COUNT) and mode == 0:
            depth += 1
    for uuid, same in makers.items():
        index, ident, params = same[-1]
        if len(same) > 1:
            f.warn("W_DUPLICATE_UUID", "This action has the same UUID as action[%d]. Give it one of its own, so that it is clear "
                                       "whose output is meant." % same[0][0], index, ident)
        if uuid not in used and params.get("CustomOutputName"):
            f.note("I_UNUSED_OUTPUT", "Nothing uses the output %r." % params["CustomOutputName"], index, ident)


def check_output(f, index, ident, ref, makers):
    if not makers:
        f.error("E_DANGLING_REF", "This uses the output of an action that is not in the shortcut (%s)." % ref.get("OutputUUID"), index, ident)
        return
    made_at, _, params = makers[0]
    if made_at >= index:
        f.warn("W_FORWARD_REF", "This uses the output of action[%d], which has not run yet." % made_at, index, ident)
    name, shown = params.get("CustomOutputName"), ref.get("OutputName")
    if name and shown and name != shown:
        f.warn("W_OUTPUT_NAME", "This calls the output of action[%d] %r, but that action names it %r. Check that it is the output you mean."
               % (made_at, shown, name), index, ident)


def check_input(f, plist, actions):
    types = plist.get("WFWorkflowTypes")
    if isinstance(types, list) and "ActionExtension" in types:
        return
    if any(ref["Type"] == "ExtensionInput" for _, _, params in actions for ref in references(params)):
        f.note("I_NOT_IN_SHARE_SHEET", "The shortcut uses Shortcut Input but is not in the share sheet. Add \"ActionExtension\" to its types, "
                                       "unless another shortcut or an automation gives it the input.")


def check_questions(f, plist, actions):
    """An import question finds its action by its place in the list, so adding an action above breaks it."""
    idents, fields = {}, {}
    for index, ident, params in actions:
        known = ACTIONS.get(ident, {})
        idents[index], fields[index] = ident, {*params, *known.get("fields", ()), *known.get("also", ())}
    for question in plist.get("WFWorkflowImportQuestions") or []:
        index, key = question.get("ActionIndex"), question.get("ParameterKey")
        if index not in idents:
            where = "but there is no action %s." % index
        elif key not in fields[index] and idents[index] in ACTIONS:
            where = "of action %d (%s), which has no such field." % (index, name_of(idents[index]))
        else:
            continue
        right = [number for number in fields if key in fields[number]]
        f.warn("W_IMPORT_QUESTION", 'The import question "%s" fills %s %s%s' % (
            question.get("Text"), key, where, " Set its ActionIndex to %d." % right[0] if len(right) == 1 else ""))


def check_ending(f, actions):
    for index, ident, _ in reversed(actions):
        if ident in SHOWS_NOTHING:
            f.warn("W_NO_VISIBLE_OUTPUT", "The shortcut ends here and shows nothing. End with an action people can see, such as Show "
                                          "Content, unless another shortcut uses the result.", index, ident)
        if ident != A + "comment":
            return


# --- the command -------------------------------------------------------------

def load_any(path):
    """Load a signed or unsigned shortcut for a command, or exit with one plain sentence."""
    try:
        return load_shortcut(path)
    except ShortcutFileError as exc:
        sys.exit(str(exc))


def describe(item):
    """One finding on one line."""
    where = "" if item["actionIndex"] is None else " action[%d]%s:" % (
        item["actionIndex"], " " + name_of(item["actionId"]) if item["actionId"] else "")
    return "%s %s%s %s" % (item["severity"].upper(), item["code"], where, item["message"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="a .shortcut file, signed or not, or an iCloud link")
    ap.add_argument("--target", choices=["ios", "macos", "both"], default="ios", help="ios covers iPhone and iPad (default)")
    ap.add_argument("--min-os", type=int, help="oldest OS version the shortcut has to run on, such as 18")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fail-on-warning", action="store_true")
    args = ap.parse_args()

    plist = load_any(args.file)
    report, failed = {}, False
    for target in ["ios", "macos"] if args.target == "both" else [args.target]:
        found = validate(plist, target, args.min_os)
        errors, warnings, notes = (found.by(severity) for severity in ("error", "warning", "info"))
        failed = failed or bool(errors or args.fail_on_warning and warnings)
        report[target] = {"errors": errors, "warnings": warnings, "info": notes, "summary": {
            "errorCount": len(errors), "warningCount": len(warnings), "infoCount": len(notes), "target": target, "minOS": args.min_os}}
        if not args.json:
            print("%s (%s), checked for %s" % (args.file, "signed" if is_signed(args.file) else "not signed yet",
                                               "iPhone and iPad" if target == "ios" else "Mac"))
            for item in found.items:
                print("  " + describe(item))
            print("  %s: %d error(s), %d warning(s)" % ("FAILED" if errors else "PASSED", len(errors), len(warnings)))
    if args.json:
        print(json.dumps(report if len(report) > 1 else report[args.target], indent=2, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
