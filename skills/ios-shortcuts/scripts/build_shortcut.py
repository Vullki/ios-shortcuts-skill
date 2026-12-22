#!/usr/bin/env python3
"""build_shortcut.py — turn a JSON spec into an unsigned shortcut file.

    python build_shortcut.py spec.json                 # writes "<name>.unsigned.shortcut"
    python build_shortcut.py spec.json -o out.unsigned.shortcut
    python build_shortcut.py spec.json --target both   # has to run on iPhone and on Mac

SKILL.md shows how to write a spec and assets/spec.schema.json lists every key.
validate_shortcut.py checks the result; when it finds an error, nothing is written.
Sign the file afterwards with sign_shortcut.py, because an iPhone only opens signed ones.

Exit codes: 0 written, 1 nothing written.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import plistlib
import re
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apple_actions import ACTIONS  # noqa: E402
from shortcut_lib import A, COUNT, IF, MENU, ShortcutBuilder, SpecError, set_uuid_seed  # noqa: E402
from validate_shortcut import describe, validate  # noqa: E402

try:  # keep UTF-8 printable on legacy Windows consoles (cp1252)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# --- what each "do" of a spec writes -----------------------------------------


def verb(action, keys, output=None, **left_out):
    """A verb that writes one action.

    keys maps the keys of the spec to the fields of the action, output names the result when the spec has
    no "as", and left_out holds what a key means when the spec leaves it out.
    """
    needed = [key for key, field in keys.items() if field in ACTIONS[A + action].get("needs", ()) and key not in left_out]

    def add(b, step):
        for key in needed:
            step[key]  # a missing one raises KeyError, which build() words
        values = {**left_out, **step}
        b.raw(A + action, {field: values.get(key) for key, field in keys.items()}, step.get("as", output))
    return set(keys), add


def add_text(b, step):
    text = step.get("text", "")
    b.raw(A + "gettext", {"WFTextActionText": text}, step.get("as"))
    if "importQuestion" in step:
        b.import_questions.append({"ActionIndex": len(b.actions) - 1, "Category": "Parameter", "ParameterKey": "WFTextActionText",
                                   "Text": step["importQuestion"], "DefaultValue": text})


def add_ask(b, step):
    kind = step.get("inputType", "Text")
    default = "WFAskActionDefaultAnswer" + ("" if kind == "Text" else str(kind).replace(" and ", "And"))  # each kind has its own
    b.raw(A + "ask", {"WFAskActionPrompt": step.get("prompt"), "WFInputType": kind, default: step.get("default"),
                      "WFAllowsMultilineText": step.get("multiline")}, step.get("as"))


def add_download(b, step):
    bodies = {"json": ("JSON", "WFJSONValues"), "form": ("Form", "WFFormValues"), "body": ("File", "WFRequestVariable")}
    given = [key for key in bodies if key in step]
    if len(given) > 1:
        raise SpecError('a request has one body. Keep one of "%s".' % '", "'.join(given))
    fields = {"WFURL": step["url"], "WFHTTPMethod": step.get("method", "POST" if given else "GET")}
    if "headers" in step:
        fields.update(ShowHeaders=True, WFHTTPHeaders=step["headers"])
    for key in given:
        fields.update({"WFHTTPBodyType": bodies[key][0], bodies[key][1]: step[key]})
    b.raw(A + "downloadurl", {**fields, **step.get("extra", {})}, step.get("as"))


WHATSAPP = {"BundleIdentifier": "net.whatsapp.WhatsApp", "Name": "WhatsApp", "TeamIdentifier": "57T9237FN3",
            "IntentClassName": "INSendMessageIntent"}


def whatsapp_contact(number):
    """A recipient as a contact card, the form that is proven to reach WhatsApp on an iPhone."""
    number = re.sub(r"[\s().-]", "", str(number))
    if not re.fullmatch(r"\+\d{8,15}", number):
        raise SpecError('WhatsApp needs a phone number with its country code, such as "+15555550100". For a number the iPhone '
                        'asks for, open "https://wa.me/{number}?text={message}" instead.')
    card = "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;%s;;;\r\nFN:%s\r\nTEL;TYPE=CELL:%s\r\nEND:VCARD\r\n" % (number, number, number)
    return {"WFContactData": card.encode(), "WFContactMultivalue": 0, "WFContactProperty": 3}


def add_message(b, step):
    fields = {"WFSendMessageContent": step["content"], "WFSendMessageActionRecipients": step.get("recipients"),
              "ShowWhenRun": step.get("showWhenRun", False)}
    app = step.get("app")
    if app == "WhatsApp":
        to = step["recipients"]
        cards = [whatsapp_contact(number) for number in (to if isinstance(to, list) else [to])]
        fields.update(IntentAppDefinition=dict(WHATSAPP), WFSendMessageActionRecipients={
            "Value": {"WFContactFieldValues": cards}, "WFSerializationType": "WFContactFieldValue"})
    elif app is not None:
        raise SpecError('"app" can only be "WhatsApp". Without it, the message goes out as iMessage or SMS.')
    b.raw(A + "sendmessage", fields, step.get("as"))


def item_of_list(which):
    return {"input"}, lambda b, step: b.raw(A + "getitemfromlist", {"WFInput": step.get("input", "$input"), "WFItemSpecifier": which},
                                            step.get("as", which))


def add_calculate(b, step):
    sign = step.get("operation", "+")
    b.raw(A + "math", {"WFInput": step.get("input", "$input"), "WFMathOperation": {"*": "×", "/": "÷"}.get(sign, sign),
                       "WFMathOperand": step["operand"]}, step.get("as"))


# "do" -> (the keys it takes besides "do" and "as", the function that writes it)
VERBS = {
    "raw": ({"identifier", "parameters"}, lambda b, s: b.raw(s["identifier"], s.get("parameters"), s.get("as"))),
    "text": ({"text", "importQuestion"}, add_text),
    "comment": verb("comment", {"text": "WFCommentActionText"}),
    "show": verb("showresult", {"text": "Text"}),
    "alert": verb("alert", {"title": "WFAlertActionTitle", "message": "WFAlertActionMessage", "cancel": "WFAlertActionCancelButtonShown"},
                  title="", cancel=False),
    "notify": verb("notification", {"title": "WFNotificationActionTitle", "body": "WFNotificationActionBody",
                                    "sound": "WFNotificationActionSound"}, sound=True),
    "ask": ({"prompt", "inputType", "default", "multiline"}, add_ask),
    "setvar": verb("setvariable", {"name": "WFVariableName", "input": "WFInput"}),
    "getvar": ({"name"}, lambda b, s: b.raw(A + "getvariable", {"WFVariable": "$var:" + s["name"]}, s.get("as", s["name"]))),
    "url": verb("url", {"url": "WFURLActionURL"}),
    "openurl": verb("openurl", {"url": "WFInput"}),
    "download": ({"url", "method", "headers", "json", "form", "body", "extra"}, add_download),
    "quicklook": verb("previewdocument", {"input": "WFInput"}),
    "wait": verb("delay", {"seconds": "WFDelayTime"}, seconds=1),
    "getdict": verb("getvalueforkey", {"key": "WFDictionaryKey", "input": "WFInput"}),
    "getclipboard": verb("getclipboard", {}, output="Clipboard"),
    "setclipboard": verb("setclipboard", {"input": "WFInput"}),
    "detectlinks": verb("detect.link", {"input": "WFInput"}, output="URLs", input="$input"),
    "firstitem": item_of_list("First Item"),
    "lastitem": item_of_list("Last Item"),
    "changecase": verb("text.changecase", {"input": "text", "case": "WFCaseType"}, input="$input", case="lowercase"),
    "replace": verb("text.replace", {
        "input": "WFInput", "find": "WFReplaceTextFind", "replace": "WFReplaceTextReplace", "caseSensitive": "WFReplaceTextCaseSensitive",
        "regex": "WFReplaceTextRegularExpression"}, input="$input", replace="", caseSensitive=False, regex=False),
    "calculate": ({"input", "operation", "operand"}, add_calculate),
    "sendmessage": ({"recipients", "content", "app", "showWhenRun"}, add_message),
    "if": ({"input", "condition", "compare", "group"},
           lambda b, s: b.if_begin(s.get("input"), s.get("condition", 100), s.get("compare"), s.get("group"))),
    "else": ({"group"}, lambda b, s: b.otherwise(s.get("group"))),
    "endif": ({"group"}, lambda b, s: b.control_end(IF, s.get("group"), s.get("as"))),
    "menu": ({"items", "prompt", "group"}, lambda b, s: b.menu_begin(s["items"], s.get("group"), s.get("prompt"))),
    "case": ({"title", "group"}, lambda b, s: b.menu_case(s["title"], s.get("group"))),
    "endmenu": ({"group"}, lambda b, s: b.control_end(MENU, s.get("group"), s.get("as"))),
    "repeat": ({"count", "group"}, lambda b, s: b.repeat_count_begin(s.get("count", 1), s.get("group"), s.get("as"))),
    "repeateach": ({"input", "group"}, lambda b, s: b.repeat_each_begin(s["input"], s.get("group"), s.get("as"))),
    "endrepeat": ({"group"}, lambda b, s: b.control_end(None, s.get("group"), s.get("as"))),
    "endblock": ({"identifier", "group"}, lambda b, s: b.control_end(s.get("identifier"), s.get("group"), s.get("as"))),
}

# Settings of the whole shortcut -> the arguments of ShortcutBuilder.
SETTINGS = {
    "name": "name", "icon": "icon", "types": "types", "inputClasses": "input_classes", "outputClasses": "output_classes",
    "clientVersion": "client_version", "minimumClientVersion": "minimum_client_version", "hasOutputFallback": "has_output_fallback",
    "hasInputVariables": "has_input_variables"}


def check_keys(what, given, known):
    for key in given:
        if key not in known:
            near = difflib.get_close_matches(key, known, n=1)
            raise SpecError('%s has no "%s".%s' % (what, key, ' Did you mean "%s"?' % near[0] if near else " It takes: %s." % ", ".join(sorted(known))))


def build(spec):
    """The ShortcutBuilder that holds everything a spec asks for. Raises SpecError when the spec has a mistake."""
    if not isinstance(spec, dict) or not isinstance(spec.get("actions"), list):
        raise SpecError('a spec is a JSON object with a "name" and a list of "actions".')
    if not isinstance(spec.get("name"), str) or not spec["name"].strip():
        raise SpecError('the spec needs a "name". It becomes the name of the shortcut on the iPhone.')
    check_keys("a spec", spec, [*SETTINGS, "actions", "$schema"])
    b = ShortcutBuilder(**{SETTINGS[key]: value for key, value in spec.items() if key in SETTINGS})
    for index, step in enumerate(spec["actions"]):
        do = step.get("do") if isinstance(step, dict) else None
        try:
            if do not in VERBS:
                near = difflib.get_close_matches(str(do), VERBS, n=1)
                raise SpecError('there is no "%s".%s For any other action, use "raw" with what find_action.py shows.'
                                % (do, ' Did you mean "%s"?' % near[0] if near else ""))
            keys, add = VERBS[do]
            check_keys(do, step, {"do", "as", *keys})
            add(b, step)
        except KeyError as exc:
            raise SpecError('actions[%d] (%s): it needs "%s".' % (index, do, exc.args[0])) from None
        except SpecError as exc:
            raise SpecError("actions[%d] (%s): %s" % (index, do, exc)) from None
    return b


# --- the command -------------------------------------------------------------

def safe_filename(name):
    """A file name every system accepts. The name of the file is the name of the shortcut on the iPhone."""
    return re.sub(r'[<>"?*\x00-\x1f]', "", re.sub(r"[/\\|:]", "-", name)).strip(" .") or "Shortcut"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", help="the JSON spec")
    ap.add_argument("-o", "--output", help='where to write the file (default: "<name>.unsigned.shortcut" in this folder)')
    ap.add_argument("--target", "--lint-target", choices=["ios", "macos", "both"], default="ios", help="ios covers iPhone and iPad (default)")
    ap.add_argument("--min-os", "--lint-min-os", type=int, help="oldest OS version the shortcut has to run on, such as 18")
    ap.add_argument("--xml", action="store_true", help="write the file as readable XML")
    ap.add_argument("--stdout", action="store_true", help="print the shortcut as JSON and write no file")
    ap.add_argument("--seed", type=uuid.UUID, help="a UUID; the same seed and spec always give the same file")
    args = ap.parse_args()
    if args.seed:
        set_uuid_seed(str(args.seed))

    try:
        with open(args.spec, encoding="utf-8-sig") as file:
            b = build(json.load(file))
    except (OSError, ValueError) as exc:
        print("Nothing written. %s: %s" % (args.spec, exc))
        return 1
    plist, errors, warnings = b.to_plist(), [], []
    for target in ["ios", "macos"] if args.target == "both" else [args.target]:
        found = validate(plist, target, args.min_os)
        errors += map(describe, found.by("error"))
        # Braces that are still in a text were written with {{ }} on purpose; build() refuses the others.
        warnings += [describe(item) for item in found.by("warning") if item["code"] != "W_LITERAL_PLACEHOLDER"]
    for line in dict.fromkeys(errors + warnings):  # both platforms can report the same thing
        print(line)
    if errors:
        print("Nothing written. Fix the errors in the spec and build again; references/lint-rules.md explains the codes.")
        return 1

    if args.stdout:
        print(json.dumps(plist, indent=2, ensure_ascii=False, default=str))
        return 0
    output = args.output or safe_filename(b.name) + ".unsigned.shortcut"
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    b.dump(output, plistlib.FMT_XML if args.xml else plistlib.FMT_BINARY)
    count = len(b.actions)
    print('Wrote "%s" (%d action%s), still unsigned.\nNext: sign_shortcut.py "%s"' % (output, count, "" if count == 1 else "s", output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
