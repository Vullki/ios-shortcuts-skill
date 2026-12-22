"""apple_actions.py — Apple's built-in Shortcuts actions: which exist, their fields, what each field takes.

The list itself is assets/apple-actions.json (its "about" entry names the source). Agents read it
through find_action.py; the linter and the builder read it through this module.
"""
from __future__ import annotations

import difflib
import json
import math
import os
import re

PREFIX = "is.workflow.actions."

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "apple-actions.json"),
          encoding="utf-8") as _fh:
    ACTIONS = json.load(_fh)["actions"]

# What a field takes, worded as what to write in a build spec.
TAKES = {
    "text": 'text; {name} puts a variable in it',
    "plain text": "text without variables",
    "variable": 'a variable: "{name}"',
    "text or variable": 'a variable "{name}", or text',
    "number": 'a number, or a variable "{name}"',
    "number or text": 'a number, or a variable "{name}"',
    "bare number": 'a number without quotes, or a variable "{name}"',
    "switch": "true or false",
    "date": 'a date as text, such as "tomorrow at 9:00", or "{name}"',
    "dictionary": 'a JSON object: {"key": "value"}',
    "list": 'a JSON list of texts: ["one", "two"]',
    "file": 'a variable that holds a file: "{name}"',
    "shortcut": 'the name of the shortcut, as text',
    "contacts": 'a phone number or email address, a list of them, or a variable "{name}"',
    "quantity": 'an amount with its unit: {"amount": 5, "unit": "min"}',
    "place": 'a variable that holds a location: "{name}"',
    "app": 'the app: {"BundleIdentifier": "com.apple.mobilesafari", "Name": "Safari", "TeamIdentifier": "0000000000"}',
    "choice": 'one of the choices the app shows, as text, or a variable "{name}"',
    "unit": 'the unit, such as "km", "mi", "kg", "lb", "°C" or "°F", or a variable "{name}"',
    "if input": 'a variable: "{name}"',
    "filter": 'conditions that all have to be true: [["Is Completed", "is", false], ["Due Date", "is today"]]. '
              'The properties: references/file-format.md, "Find actions"',
    "condition code": "a comparison, such as 100 (has any value) or 99 (contains)",
    "conditions": "copy its shape from a shortcut made in the app",
    "other": "copy its shape from a shortcut made in the app",
}

# WFCondition of an If action -> how the app words it.
CONDITIONS = {
    0: "is less than", 1: "is less than or equal to", 2: "is greater than", 3: "is greater than or equal to",
    4: "is", 5: "is not", 8: "begins with", 9: "ends with", 99: "contains", 999: "does not contain",
    100: "has any value", 101: "does not have any value",
    1000: "is in the next", 1001: "is in the last", 1002: "is today", 1003: "is between",
}
_OTHER_WORDS = {"equals": 4, "is equal to": 4, "does not equal": 5, "is not equal to": 5, "less than": 0,
                "greater than": 2, "is before": 0, "is after": 2, "exists": 100, "does not exist": 101, "starts with": 8}


def condition_code(words):
    """The WFCondition number for a comparison written in words, or None."""
    names = {**_OTHER_WORDS, **{name: code for code, name in CONDITIONS.items()}}
    return {_squash(name): code for name, code in names.items()}.get(_squash(words))


def field_kind(identifier, key):
    """What a field takes: a key of TAKES, a list of allowed choices, or None when the field is unknown."""
    field = ACTIONS.get(identifier, {}).get("fields", {}).get(key)
    return field[1] if field else None


def _squash(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _spellings():
    """Every way an action may be written, squashed: its identifier and its name in the app."""
    out = {}
    for identifier, action in ACTIONS.items():
        if action.get("old"):
            continue
        for name in (identifier.replace(PREFIX, ""), action["name"]):
            out.setdefault(_squash(name), identifier)
    return out


def closest(identifier):
    """The real action an invented identifier most likely means, or None."""
    wanted, known = _squash(identifier.replace(PREFIX, "")), _spellings()
    if wanted in known:
        return known[wanted]
    match = difflib.get_close_matches(wanted, known, n=1, cutoff=0.7)
    return known[match[0]] if match else None


SMALL_WORDS = set("""a am an and any are at be been can could did do does for from get he her here him how i in into is it just let lets like
    may me might my need not of off on or our please she should some that the their them there they this to up us want was we were what
    where which who whom whose why will with would you your""".split())


def _words(text):
    """The words of a text without small words and plural endings. Small words alone stay."""
    words = [w[:-1] if len(w) > 3 and w[-1] == "s" and w[-2] != "s" and w != "news" else w
             for w in re.findall(r"[a-z0-9]+", text.lower())]
    return [w for w in words if w not in SMALL_WORDS] or words


def _phrases(called):
    """The entries of two or more words, without their spaces and small words."""
    return {"".join(_words(phrase)) for phrase in called if " " in phrase}


def search(query, limit=12):
    """Identifiers of the actions that fit some words, best first: by name, identifier, what people call it, and fields.
    A word that few actions have counts more. Actions of the Mac and of services count less than those of every iPhone."""
    query = query.replace(PREFIX, "")
    wanted, whole = _words(query), "".join(_words(query))
    found, seen = {}, dict.fromkeys(wanted, 0)
    for identifier, action in ACTIONS.items():
        if action.get("old"):
            continue
        name, called, more = _words(action["name"]), action.get("words", "").split(", "), action.get("more", "").split(", ")
        short, joined = _squash(identifier.replace(PREFIX, "")), "".join(name)
        others, further = ({word for phrase in phrases for word in _words(phrase)} for phrases in (called, more))
        labels = {word for label, _ in action["fields"].values() for word in _words(label)}
        places = {word: 4 + (word in others) / 2 if word in name else 3 if word in others
                  else 2 if word in further or len(word) > 2 and (word in joined or word in short) else 1 if word in labels else 0
                  for word in seen}
        for word in seen:
            seen[word] += places[word] > 0
        rank = 0 if _squash(query) in (_squash(action["name"]), short) else 1 if whole in _phrases(called) else 2 if whole in _phrases(more) else 3
        if any(places.values()):
            found[identifier] = rank, places, set(_words(action.get("app", "")))
    rare = {word: math.log(1 + len(ACTIONS) / (1 + count)) for word, count in seen.items()}

    def order(identifier):
        rank, places, app = found[identifier]
        score = sum(rare[word] * points for word, points in places.items())
        if ACTIONS[identifier].get("mac"):
            score *= 0.7
        if app and not app & set(wanted):
            score *= 0.5
        return rank, -score, len(ACTIONS[identifier]["name"]), identifier
    return sorted(found, key=order)[:limit]
