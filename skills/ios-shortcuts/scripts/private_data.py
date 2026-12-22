"""private_data.py — list what looks private in a shortcut, before it leaves the computer.

Finds phone numbers, email addresses, contact cards, saved places, long numbers,
and passwords or keys. It helps a person decide; it is not a guarantee, because
names and messages can be private too. Values come back shortened, so the list
itself is safe to show in a chat.

Zero dependencies: Python 3 stdlib only.
"""
from __future__ import annotations

from collections import namedtuple
import re

Found = namedtuple("Found", "action kind shown")   # action is None for the shortcut's own settings

# Values that Shortcuts writes itself.
IGNORED_KEYS = {
    "UUID", "GroupingIdentifier", "OutputUUID", "OutputName", "Type", "WFSerializationType",
    "WFWorkflowActionIdentifier", "BundleIdentifier", "TeamIdentifier", "AppIntentIdentifier",
    "WFWorkflowClientVersion", "WFWorkflowClientRelease", "WFWorkflowMinimumClientVersionString", "WFWorkflowIcon",
}
PLACE_KEYS = {"Latitude", "Longitude", "latitude", "longitude", "placemark"}

SECRET_NAME = (r"(?:api[-_ ]?key|access[-_ ]?key|private[-_ ]?key|token|secret|passw(?:or)?d|passcode|pwd|"
               r"authorization|bearer|cookie|credential)")
SCHEME = r"(?:(?:bearer|basic|token)\s+)?"
SECRET_SHAPES = [re.compile(pattern, re.IGNORECASE) for pattern in (
    r"\b(sk-[\w-]{16,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|xox[a-z]-[\w-]{10,}|hf_\w{20,}|"
    r"AIza[\w-]{30,}|AKIA[0-9A-Z]{12,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,})",
    r"hooks\.slack\.com/services/([\w/]+)",
    r"discord(?:app)?\.com/api/webhooks/([\w/-]+)",
    r"api\.telegram\.org/bot(\d+:[\w-]+)",
    r"maker\.ifttt\.com/\S+?/key/([\w-]+)",
    r"://[^/\s:@]+:([^/\s@]+)@",
    r"[?&](?:key|sig|signature)=([^&#\s]{6,})",
    SECRET_NAME + r"[\"']?\s*[=:]\s*[\"']?" + SCHEME + r"([^\s\"'&,;}#]{6,})",
    r"\bbearer\s+([\w.~+/=-]{8,})",
)]
COORDINATES = re.compile(r"-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_LINK = re.compile(r"(?:wa\.me/|[?&]phone=|\b(?:tel|sms|facetime|facetime-audio|callto):/*)\+?(\d{8,15})", re.IGNORECASE)
NUMBER = re.compile(r"(?<![\w.+/=-])(?:\+|00)?\(?\d[\d ().-]{5,20}\d(?![\w/])")
DATE = re.compile(r"(?:\d{4}[-./ ]\d{1,2}[-./ ]\d{1,2}|\d{1,2}[-./ ]\d{1,2}[-./ ]\d{4})(?!\d)")
DECIMAL_OR_ADDRESS = re.compile(r"\d+\.\d+|\d{1,3}(?:\.\d{1,3}){3}")


def find_private_data(plist):
    """Everything in the shortcut that looks private, as Found(action index, kind, shortened value)."""
    found = {}
    for index, action in enumerate(plist.get("WFWorkflowActions") or []):
        _walk(action, "", lambda kind, shown, at=index: found.setdefault(Found(at, kind, shown)))
    settings = {key: value for key, value in plist.items() if key != "WFWorkflowActions"}
    _walk(settings, "", lambda kind, shown: found.setdefault(Found(None, kind, shown)))
    return list(found)


def _walk(value, label, report):
    """Visit every value; label is the name of the field, header or dictionary row it sits in."""
    if isinstance(value, dict):
        if "WFKey" in value and "WFValue" in value:
            _walk(value["WFValue"], _first_text(value["WFKey"]), report)
            return
        if PLACE_KEYS & set(value):
            report("saved place", "a location")
        for key, item in value.items():
            if key not in IGNORED_KEYS:
                _walk(item, label if key in ("Value", "string") else key, report)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _walk(item, label, report)
    elif isinstance(value, bytes):
        if b"BEGIN:VCARD" in value:
            report("contact card", "a contact")
    elif isinstance(value, str):
        _scan(value, label, report)


def _first_text(value):
    while isinstance(value, dict):
        value = value.get("string", value.get("Value"))
    return value if isinstance(value, str) else ""


def _scan(text, label, report):
    text = text.replace("\ufffc", " ")              # where a variable goes
    if "BEGIN:VCARD" in text:
        report("contact card", "a contact")
        return
    if re.search(SECRET_NAME, label, re.IGNORECASE):
        value = re.sub("^" + SCHEME, "", text.strip() + " ", flags=re.IGNORECASE).strip()
        if len(value) >= 6:
            report("password or key", _secret(value))
            return
    for shape in SECRET_SHAPES:
        for match in shape.finditer(text):
            value = match.group(1)
            if len(value) >= 12 or re.search(r"\d", value):
                report("password or key", _secret(value))
                text = text.replace(value, " ")
    for match in COORDINATES.finditer(text):
        report("saved place", "a location")
    for match in EMAIL.finditer(text):
        name, _, domain = match.group().partition("@")
        report("email address", "%s…@%s" % (name[0], domain))
    for match in PHONE_LINK.finditer(text):
        report("phone number", _phone(match.group(1)))
    for match in NUMBER.finditer(COORDINATES.sub(" ", EMAIL.sub(" ", PHONE_LINK.sub(" ", text)))):
        written = match.group()
        digits = re.sub(r"\D", "", written)
        if len(digits) < 8 or DATE.match(written) or DECIMAL_OR_ADDRESS.fullmatch(written):
            continue
        if written != digits or digits.startswith("00"):
            if len(digits) <= 15:
                report("phone number", _phone(written))
        else:
            report("long number", "%s…%s (%d digits)" % (digits[:2], digits[-2:], len(digits)))


def _secret(value):
    return "%s… (%d characters)" % (value[:4] if len(value) >= 12 else value[:1], len(value))


def _phone(written):
    digits = re.sub(r"\D", "", written)
    return "%s%s…%s" % ("+" if "+" in written else "", digits[:3], digits[-2:])
