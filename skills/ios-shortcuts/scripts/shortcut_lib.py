"""shortcut_lib.py — read shortcut files, and write actions in the shapes the Shortcuts app uses.

An unsigned .shortcut file is a property list: some settings, and WFWorkflowActions, the list of actions.
Every action has an identifier and its fields. references/file-format.md describes the format. Python's
standard library is all this needs.
"""
from __future__ import annotations

import difflib
import json
import os
import plistlib
import re
import uuid
from xml.parsers.expat import ExpatError

from apple_actions import ACTIONS, CONDITIONS, PREFIX as A, condition_code, field_kind
from icloud import LinkError, read_link
from signed_file import MAGIC as SIGNED_MAGIC, SignedFileError, read_signed_plist

PLACEHOLDER = "\ufffc"  # the character that marks the place of a variable inside a text
UUID_RE = re.compile(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", re.IGNORECASE)
LOOP_VARIABLE = re.compile(r"Repeat (?:Item|Index)(?: (\d+))?")
IF, MENU, EACH, COUNT = A + "conditional", A + "choosefrommenu", A + "repeat.each", A + "repeat.count"
BLOCKS = {IF: "If", MENU: "menu", EACH: "Repeat with Each", COUNT: "Repeat"}
DEFAULT_ICON = {"WFWorkflowIconGlyphNumber": 61440, "WFWorkflowIconStartColor": 431817727}

# Fields where braces are ordinary characters: scripts, patterns, notes, keys such as {Exif}.
BRACES_BELONG = {"WFJavaScript", "Script", "WFSSHScript", "WFReplaceTextFind", "WFMatchTextPattern", "WFCommentActionText",
                 "WFDictionaryKey"}


# --- reading files -----------------------------------------------------------

class ShortcutFileError(ValueError):
    """The file cannot be opened as a shortcut; the message says why in one plain sentence."""


def load_shortcut(path):
    """The shortcut in a .shortcut or .plist file, signed or not, or behind an iCloud link, as a dictionary."""
    try:
        if re.match(r"\s*https?://", str(path)):
            return read_link(str(path).strip())
        with open(path, "rb") as f:
            data = f.read()
        return read_signed_plist(data) if data.startswith(SIGNED_MAGIC) else plistlib.loads(data)
    except FileNotFoundError:
        raise ShortcutFileError("File not found: %s" % path) from None
    except (LinkError, SignedFileError) as exc:
        raise ShortcutFileError("%s: %s" % (path, exc)) from None
    except (OSError, ValueError, ExpatError) as exc:
        raise ShortcutFileError("%s is not a .shortcut file that can be read (%s)."
                                % (path, type(exc).__name__)) from None


def is_signed(path):
    """Whether an iPhone installs it: a signed file, or an iCloud link, behind which Apple signs."""
    if re.match(r"\s*https?://", str(path)):
        return True
    with open(path, "rb") as f:
        return f.read(len(SIGNED_MAGIC)) == SIGNED_MAGIC


def installed_name(path):
    """The name a file gets on the iPhone: the file name decides, nothing inside the file does."""
    return re.sub(r"(\.unsigned)?\.(shortcut|plist)$", "", os.path.basename(str(path)), flags=re.IGNORECASE)


def has_old_format(plist):
    """Made before iOS 13. Shortcuts updates such a file when it opens or signs it, so its fields still look different."""
    version = re.match(r"\d+", str(plist.get("WFWorkflowClientVersion") or ""))
    return bool(version) and int(version.group()) < 1000


# --- values ------------------------------------------------------------------

def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def as_number(text):
    """The number that a text spells, or None."""
    if not re.fullmatch(r"-?\d+(\.\d+)?", text):
        return None
    return float(text) if "." in text else int(text)


def utf16_len(text):
    """Length as iOS counts it, in UTF-16 units: an emoji is 2."""
    return len(text.encode("utf-16-le")) // 2


def references(value):
    """Every variable used inside a value."""
    if isinstance(value, dict):
        kind = value.get("Type")
        if kind in ("ActionOutput", "ExtensionInput", "DeviceDetails") or kind == "Variable" and "VariableName" in value:
            yield value
        for inner in value.values():
            yield from references(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from references(inner)


def action_output_ref(out_uuid, name):
    return {"Type": "ActionOutput", "OutputUUID": out_uuid, "OutputName": name}


def variable_ref(name):
    return {"Type": "Variable", "VariableName": name}


def attachment(ref):
    """A field that holds one variable."""
    return {"Value": ref, "WFSerializationType": "WFTextTokenAttachment"}


def token_string(text, refs):
    """A text that holds variables; refs maps the UTF-16 offset of each placeholder to its variable."""
    return {"Value": {"string": text, "attachmentsByRange": {"{%d, 1}" % offset: ref for offset, ref in refs.items()}},
            "WFSerializationType": "WFTextTokenString"}


def variable_name(ref):
    return str(ref.get("OutputName") or ref.get("VariableName")
               or {"ExtensionInput": "Shortcut Input", "CurrentDate": "Current Date"}.get(ref.get("Type"), ref.get("Type")))


def spell_out(value, name=variable_name):
    """The characters of a text with variables, with the name of each variable in its place."""
    refs = {int(key[1:].split(",")[0]): ref for key, ref in (value.get("attachmentsByRange") or {}).items()}
    out, offset = "", 0
    for char in value.get("string", ""):
        ref = refs.get(offset)
        out += name(ref) if ref else char
        offset += utf16_len(char)
    return out


# --- UUIDs and icons ---------------------------------------------------------

_seed, _count = None, 0


def set_uuid_seed(seed):
    """Make every following UUID predictable, so that one spec always gives the same file. None ends this."""
    global _seed, _count
    _seed, _count = seed, 0


def new_uuid():
    global _count
    if _seed is None:
        return str(uuid.uuid4()).upper()
    _count += 1
    return str(uuid.uuid5(uuid.UUID(_seed), "action-%d" % _count)).upper()


def normalize_icon(icon):
    """The icon of a spec, {"glyph": "airplane", "color": "blue"}, as the numbers iOS uses."""
    icon = icon or {}
    return {key: _icon_number(kind, icon.get(short, icon.get(key, DEFAULT_ICON[key])))
            for key, short, kind in (("WFWorkflowIconGlyphNumber", "glyph", "glyphs"), ("WFWorkflowIconStartColor", "color", "colors"))}


def _icon_number(kind, value):
    if not isinstance(value, str):
        return value
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icons.json"), encoding="utf-8") as file:
        icons = json.load(file)
    called = {name.lower(): name for name in icons[kind]}
    for name, words in icons["words"].items() if kind == "glyphs" else ():
        for word in words.split(", "):  # an everyday word, such as "gym", means the first glyph people call that
            called.setdefault(word, name)
    if value.lower() in called:
        return icons[kind][called[value.lower()]]
    near = dict.fromkeys(called[word] for word in difflib.get_close_matches(value.lower(), called, n=5))
    raise SpecError('there is no icon %s called "%s".%s assets/icons.json lists them all.' % (
        "colour" if kind == "colors" else "glyph", value, " Close: %s." % ", ".join(near) if near else ""))


# --- writing actions ---------------------------------------------------------

class SpecError(ValueError):
    """The spec asks for something that cannot be written; the message says what to change."""


IN_BRACES = re.compile(r"\{\{([^{}\n]+)\}\}|\{([^{}\n]+)\}")
NAME = re.compile(r"[^\W\d]\w*(?: \w+)*")  # what in braces has to be a variable; {"a": 1} and {1,3} are just text
BUILT_IN = {"input": "ExtensionInput", "now": "CurrentDate"}  # {input} and {now} are there without an action

# A field that only takes a variable gets one: the value goes into an action of its own first.
# type of the value -> (action, field, name of its output)
HOLDERS = {str: ("gettext", "WFTextActionText", "Text"), int: ("number", "WFNumberActionNumber", "Number"),
           float: ("number", "WFNumberActionNumber", "Number"), list: ("list", "WFItems", "List"),
           dict: ("dictionary", "WFItems", "Dictionary")}

# The conditions of Find actions. Some lists start with conditions the app never removes, some properties are a choice from a menu.
FIRST_CONDITIONS = {"calendarevents": '["Start Date", "is today"]',
                    "health.quantity": '["Type", "is", "Steps"], ["Start Date", "is in the last", [7, "days"]]'}
MENU_PROPERTIES = {"reminders": ("List", "Priority"), "calendarevents": ("Calendar",), "music": ("Media Kind",),
                   "photos": ("Media Type", "Photo Type"), "health.quantity": ("Type", "Source")}
NO_UNIT = ("reminders", "calendarevents", "music", "health.quantity")  # the other Find actions write "Unit": 4 with every value
UNITS = {"seconds": 128, "minutes": 64, "hours": 32, "days": 16, "weeks": 8192, "months": 8, "years": 4}

# Units of measurement: the symbols the app writes, and the words people use for them.
SYMBOLS = {
    "Length": "Mm km hm dam m dm cm mm µm nm pm in ft yd mi smi ly NM ftm fur ua pc", "Mass": "kg g dg cg mg µg ng pg oz lb st t ton ct slug",
    "Temperature": "°C °F K", "Duration": "hr min s ms µs ns ps", "Speed": "m/s km/h mph kn",
    "Area": "Mm² km² m² cm² mm² µm² nm² in² ft² yd² mi² ac a ha", "Volume": "ML kL L dL cL mL km³ m³ dm³ cm³ mm³ in³ ft³ yd³ mi³ af bu tsp tbsp cup pt qt gal",
    "Energy": "kJ J kCal cal kWh", "Power": "TW GW MW kW W mW hp", "Pressure": "N/m² GPa MPa kPa hPa inHg bar mbar mmHg psi",
}
SPOKEN = {
    "km": "kilometer kilometre", "m": "meter metre", "cm": "centimeter centimetre", "mm": "millimeter millimetre", "mi": "mile", "yd": "yard",
    "ft": "foot feet", "in": "inch inches", "kg": "kilogram kilo", "g": "gram", "mg": "milligram", "lb": "pound lbs", "oz": "ounce", "st": "stone",
    "°C": "celsius centigrade °c c", "°F": "fahrenheit °f f", "K": "kelvin", "L": "liter litre l", "mL": "milliliter millilitre ml", "gal": "gallon",
    "pt": "pint", "km/h": "kmh kph", "kn": "knot", "ac": "acre", "ha": "hectare", "kcal": "calorie kilocalorie",
    "hr": "hour h", "min": "minute", "sec": "second", "days": "day", "weeks": "week", "months": "month", "years": "year",
}
SPOKEN_AS = {word: symbol for symbol, words in SPOKEN.items() for word in words.split()}
WRITTEN = set(SPOKEN).union(*(symbols.split() for symbols in SYMBOLS.values()))


def unit_symbol(written):
    """A unit the way the app writes it: "miles" becomes "mi". What it does not know stays as it is."""
    word = str(written).strip()
    if word not in WRITTEN:
        for form in (word.lower(), re.sub("s$", "", word.lower())):
            if form in SPOKEN_AS or form in WRITTEN:
                return SPOKEN_AS.get(form, form)
    return word


class ShortcutBuilder:
    """Collects actions and writes them as a shortcut."""

    def __init__(self, name, client_version="2700.0.4", minimum_client_version=900, icon=None, types=None, input_classes=None,
                 output_classes=None, has_output_fallback=False, has_input_variables=False):
        self.name = name
        self.client_version = client_version
        self.minimum_client_version = minimum_client_version
        self.icon = normalize_icon(icon)
        self.types = types or []
        self.input_classes = ["WFStringContentItem"] if input_classes is None else input_classes
        self.output_classes = output_classes or []
        self.has_output_fallback = has_output_fallback
        self.has_input_variables = has_input_variables
        self.import_questions = []
        self.actions = []
        self.refs = {}  # {name} -> the variable it stands for
        self._open_blocks = []

    def raw(self, identifier, parameters=None, as_name=None, uuid_value=None):
        """Add an action, with every field in the shape the app writes it. Returns the UUID of the action."""
        params = {"UUID": uuid_value or new_uuid()}
        if as_name:
            params["CustomOutputName"] = as_name
        parameters = dict(parameters or {})
        if identifier.startswith(A + "measurement."):
            self._measure(parameters)
        for key, value in parameters.items():
            if value is None:
                continue
            try:
                params[key] = self._field(identifier, key, value)
            except SpecError as exc:
                raise SpecError("%s: %s" % (key, exc)) from None
        if isinstance(params.get("WFWorkflow"), dict) and "workflowName" in params["WFWorkflow"]:
            params.setdefault("WFWorkflowName", params["WFWorkflow"]["workflowName"])  # the app writes this name twice
        if "intent" in ACTIONS.get(identifier, {}):  # an action of an app says which of the app's intents it runs
            bundle, app, intent = ACTIONS[identifier]["intent"]
            params.setdefault("AppIntentDescriptor", {"TeamIdentifier": "0000000000", "BundleIdentifier": bundle, "Name": app,
                                                      "AppIntentIdentifier": intent})
        self.actions.append({"WFWorkflowActionIdentifier": identifier, "WFWorkflowActionParameters": params})
        if identifier in (A + "setvariable", A + "appendvariable") and "WFVariableName" in params:
            self.refs[params["WFVariableName"]] = variable_ref(params["WFVariableName"])
        if as_name:
            self.refs[as_name] = action_output_ref(params["UUID"], as_name)
        return params["UUID"]

    # .................................................. a value of a spec in the shape its field needs

    def _field(self, identifier, key, value):
        kind = field_kind(identifier, key)
        if isinstance(value, dict) and ("WFSerializationType" in value or "Variable" in value):
            value = self._nested(value)  # already in the shape of the app
            return {"Type": "Variable", "Variable": value} if kind == "if input" and "Variable" not in value else value
        if kind in ("text", "date"):
            return self._text(value, loose=key in BRACES_BELONG)
        if kind == "plain text":
            return value
        if kind == "filter":
            return self._filter(identifier.split(".filter.")[-1], value)
        if kind == "quantity":
            return self._amount(value, identifier)
        write = {
            "variable": self._input, "if input": self._if_input, "number": self._number, "bare number": self._number,
            "number or text": self._number, "switch": self._switch, "dictionary": self._dictionary, "list": self._list,
            "contacts": self._recipients, "condition code": self._condition, "shortcut": self._shortcut,
        }.get(kind if isinstance(kind, str) else None)
        if write:
            return write(value)
        if kind == "choice" or isinstance(kind, list):
            return self._choice(value)
        return kind and self._variable(value) or self._nested(value)

    def _named(self, name):
        """The variable behind {name}, or None."""
        if name in self.refs:
            return self.refs[name]
        if name in BUILT_IN:
            return {"Type": BUILT_IN[name]}
        return variable_ref(name) if LOOP_VARIABLE.fullmatch(name) else None

    def _unknown(self, name):
        near = difflib.get_close_matches(name, self.refs, n=1)
        return SpecError("no action or variable before this one is called {%s}.%s To show the braces themselves, write {{%s}}."
                         % (name, " Did you mean {%s}?" % near[0] if near else "", name))

    def _variable(self, value):
        """The field for a value that is exactly one variable: "{name}", "$input" or "$var:Name". Otherwise None."""
        if not isinstance(value, str):
            return None
        if value == "$input":
            return attachment({"Type": "ExtensionInput"})
        if value.startswith("$var:"):
            return attachment(variable_ref(value[5:]))
        match = IN_BRACES.fullmatch(value.strip())
        name = match and match.group(2)
        ref = self._named(name) if name else None
        if name and not ref and NAME.fullmatch(name):
            raise self._unknown(name)
        return attachment(ref) if ref else None

    def _text(self, text, loose=False):
        """A text: {name} becomes the variable, {{name}} the characters {name}.

        In a loose text, such as a script, braces around an unknown name are ordinary characters.
        """
        if is_number(text):
            text = str(text)
        if not isinstance(text, str):
            raise SpecError("takes text, not %s." % json.dumps(text, default=str))
        if not loose and (text == "$input" or text.startswith("$var:")):
            return token_string(PLACEHOLDER, {0: self._variable(text)["Value"]})
        if not loose and "$var:" in text:
            raise SpecError("inside a text, write {Name} instead of $var:Name.")
        out, refs, done = "", {}, 0
        for match in IN_BRACES.finditer(text):
            escaped, name = match.groups()
            out += text[done:match.start()]
            done = match.end()
            ref = self._named(name) if name else None
            if ref:
                refs[utf16_len(out)] = ref
                out += PLACEHOLDER
            elif escaped and NAME.fullmatch(escaped) and (not loose or self._named(escaped)):
                out += "{%s}" % escaped
            elif name and NAME.fullmatch(name) and not loose:
                raise self._unknown(name)
            else:
                out += match.group()
        out += text[done:]
        return token_string(out, refs) if refs else out

    def _token(self, text):
        """A text in the shape that dictionaries need, with or without variables in it."""
        written = self._text(text)
        return written if isinstance(written, dict) else token_string(written, {})

    def _input(self, value):
        """A variable. Anything else is put into an action of its own first, and the output of that is used."""
        variable = self._variable(value)
        if variable or value is None:
            return variable
        if type(value) not in HOLDERS:
            raise SpecError("takes a variable, not %s." % json.dumps(value, default=str))
        action, field, name = HOLDERS[type(value)]
        return attachment(action_output_ref(self.raw(A + action, {field: value}), name))

    def _if_input(self, value):
        return {"Type": "Variable", "Variable": self._input(value)}

    def _number(self, value):
        number = as_number(value.strip()) if isinstance(value, str) else value
        if is_number(number):
            return number
        variable = self._variable(value)
        if variable:
            return variable
        raise SpecError('%s is not a number. Write a number, or one variable such as "{name}".' % json.dumps(value, ensure_ascii=False))

    def _switch(self, value):
        value = value if isinstance(value, bool) else self._variable(value)
        if value is None:
            raise SpecError("takes true or false, without quotes.")
        return value

    def _condition(self, value):
        code = condition_code(value) if isinstance(value, str) else value
        if code is None:
            raise SpecError('"%s" is not a comparison. Choose one of: %s.' % (value, ", ".join(CONDITIONS.values())))
        return code

    def _choice(self, value):
        """What the app fills from a picker: plain text or one variable. A text with a variable inside is dropped."""
        if self._variable(value):
            return self._variable(value)
        if isinstance(value, str) and self._text(value) != value:
            raise SpecError('takes plain text, or one variable alone. Put "%s" in a Text action first, then use its output here.' % value)
        return self._nested(value)

    def _measure(self, parameters):
        """Bring the unit of a Measurement or Convert Measurement into the shape of the app, with the type that belongs to it."""
        value, chosen = parameters.get("WFMeasurementUnit"), parameters.get("WFMeasurementUnitType")
        written = value.get("unit") if isinstance(value, dict) else value if isinstance(value, str) and not self._variable(value) else None
        if not isinstance(written, str):
            return
        symbol = unit_symbol(written) if chosen is None or chosen in SYMBOLS else written
        symbol = {"sec": "s", "kcal": "kCal"}.get(symbol, symbol)
        fits = [kind for kind, symbols in SYMBOLS.items() if symbol in symbols.split()]
        if not fits and (chosen is None or chosen in SYMBOLS and symbol.isalpha() and len(symbol) > 3):
            raise SpecError('WFMeasurementUnit: "%s" is not a unit this skill knows. Write its symbol, such as km, mi, kg, lb, °C or °F, and '
                            'its WFMeasurementUnitType.' % written)
        if chosen is not None and fits and chosen in SYMBOLS and chosen not in fits:
            raise SpecError("WFMeasurementUnit: %s is a unit of %s, not of %s." % (symbol, fits[0], chosen))
        kind = parameters["WFMeasurementUnitType"] = chosen or fits[0]
        parameters["WFMeasurementUnit"] = {**value, "unit": symbol} if isinstance(value, dict) else {"WFNSUnitSymbol": symbol, "WFNSUnitType": kind}

    def _dictionary(self, value):
        if not isinstance(value, dict):
            raise SpecError('takes a JSON object such as {"key": "value"}.')
        items = [{"WFKey": self._token(key), **self._item(inner)} for key, inner in value.items()]
        return {"Value": {"WFDictionaryFieldValueItems": items}, "WFSerializationType": "WFDictionaryFieldValue"}

    def _item(self, value):
        """A value inside a dictionary, with the number that stands for its type."""
        if isinstance(value, dict) and "WFItemType" in value:
            return {**value, "WFValue": self._token(value["WFValue"]) if isinstance(value.get("WFValue"), str) else value.get("WFValue")}
        if isinstance(value, bool):
            return {"WFItemType": 4, "WFValue": {"Value": value, "WFSerializationType": "WFNumberSubstitutableState"}}
        if is_number(value) or isinstance(value, str):
            return {"WFItemType": 3 if is_number(value) else 0, "WFValue": self._token(value)}
        if isinstance(value, list):
            return {"WFItemType": 2, "WFValue": {"Value": self._items(value), "WFSerializationType": "WFArrayParameterState"}}
        if isinstance(value, dict):
            return {"WFItemType": 1, "WFValue": {"Value": self._dictionary(value), "WFSerializationType": "WFDictionaryFieldValue"}}
        raise SpecError("a dictionary in Shortcuts has no null. Leave the key out, or use an empty text.")

    def _items(self, values):
        """The items of a list: a text without variables stands there as it is, anything else with its type."""
        return [each if isinstance(each, str) and self._text(each) == each else self._item(each) for each in values]

    def _list(self, value):
        if not isinstance(value, list):
            raise SpecError('takes a JSON list such as ["one", "two"].')
        return self._items([str(each) if is_number(each) else each for each in value])

    def _amount(self, value, identifier):
        if not isinstance(value, dict) or set(value) != {"amount", "unit"}:
            raise SpecError('takes an amount with its unit, such as {"amount": 5, "unit": "min"}.')
        number, unit = self._number(value["amount"]), unit_symbol(value["unit"])
        if identifier == A + "health.quantity.log":  # Health has its own symbols
            unit = {"°C": "degC", "°F": "degF", "sec": "s"}.get(unit, unit)
        elif not identifier.startswith(A + "measurement."):
            unit = {"s": "sec"}.get(unit, unit)
        return {"Value": {"Magnitude": number["Value"] if isinstance(number, dict) else str(number), "Unit": unit},
                "WFSerializationType": "WFQuantityFieldValue"}

    def _recipients(self, value):
        variable = self._variable(value)
        if variable:
            return variable
        entries = []
        for address in value if isinstance(value, list) else [value]:
            if not isinstance(address, str) or IN_BRACES.search(address):
                raise SpecError("takes phone numbers and email addresses as texts, or one variable alone.")
            kind, key = (2, "emailaddress") if "@" in address else (1, "phonenumber")
            entries.append({"EntryType": kind, "SerializedEntry": {"link.contentkit." + key: address}})
        return {"Value": {"WFContactFieldValues": entries}, "WFSerializationType": "WFContactFieldValue"}

    def _filter(self, what, value):
        """The conditions of a Find action: a list when all have to be true, {"any": [...]} when one is enough."""
        rows = value.get("any") if isinstance(value, dict) else value
        if not isinstance(rows, list) or not all(isinstance(row, list) and len(row) in (2, 3) for row in rows):
            raise SpecError('takes a list of conditions such as [["Title", "contains", "milk"], ["Due Date", "is today"]], '
                            'or {"any": [...]} when one of them is enough.')
        made = [self._filter_row(what, *row) for row in rows]
        if what in FIRST_CONDITIONS:
            first = json.loads("[%s]" % FIRST_CONDITIONS[what])
            if [row["Property"] for row in made[:len(first)]] != [row[0] for row in first] or made[len(first) - 1]["Operator"] < 1000:
                raise SpecError("the conditions have to start with %s, or another period." % FIRST_CONDITIONS[what])
            for row in made[:len(first)]:
                row.update(Bounded=True, Removable=False)
        return {"Value": {"WFActionParameterFilterPrefix": 0 if isinstance(value, dict) else 1, "WFContentPredicateBoundedDate": False,
                          "WFActionParameterFilterTemplates": made}, "WFSerializationType": "WFContentPredicateTableTemplate"}

    def _filter_row(self, what, name, words, value=None):
        code = self._condition(words)
        if value is None and code not in (100, 101, 1002):
            raise SpecError('"%s" needs a value to compare with.' % name)
        if value is None:
            values = {}
        elif isinstance(value, bool):
            values = {"Bool": value}
        elif code == 1003:
            if "Date" not in name or not isinstance(value, list) or len(value) != 2:
                raise SpecError('"is between" compares with two dates, such as ["{start}", "{end}"].')
            values = dict(zip(("Date", "AnotherDate"), map(self._date, value)))
        elif isinstance(value, list) or code in (1000, 1001):
            if not isinstance(value, list) or len(value) != 2 or value[1] not in UNITS:
                raise SpecError('"%s" takes a number and a unit, such as [7, "days"]. Units: %s.' % (name, ", ".join(UNITS)))
            values = {"Number": self._digits(value[0]), "Unit": UNITS[value[1]]}
        elif "Date" in name:
            values = {"Date": self._date(value)}
        elif is_number(value) or code < 4:
            values = {"Number": self._digits(value)}
        elif name in MENU_PROPERTIES.get(what, ()) and code in (4, 5):
            values = {"Enumeration": self._variable(value) or {"Value": value, "WFSerializationType": "WFStringSubstitutableState"}}
        else:
            values = {"String": self._text(value)}
        if values and what not in NO_UNIT and "Date" not in values:
            values.setdefault("Unit", 4)
        return {"Property": name, "Operator": code, "Values": values, "Removable": True}

    def _digits(self, value):
        number = self._number(value)
        return number if isinstance(number, dict) else str(number)

    def _date(self, value):
        variable = self._variable(value)
        if not variable:
            raise SpecError('a date here has to be a variable, such as "{start}", from an action like Date or Adjust Date.')
        return variable

    def _shortcut(self, value):
        return self._variable(value) or (value if isinstance(value, dict) else {"workflowName": value, "isSelf": False})

    def _nested(self, value):
        """A value this skill has no shape for: the variables in its texts are put in place, the rest stays."""
        if isinstance(value, str):
            return self._text(value)
        if isinstance(value, list):
            return [self._nested(each) for each in value]
        if isinstance(value, dict) and value.get("WFSerializationType") not in ("WFTextTokenString", "WFTextTokenAttachment"):
            return {key: self._nested(each) for key, each in value.items()}
        return value

    # .................................................. blocks: an opening action, its middle parts and a closing action

    def _open(self, identifier, fields, group=None, as_name=None):
        """Open a block. group is a name for it, or a UUID; as_name stands for the item (or the round) of a loop."""
        block = {"identifier": identifier, "name": group, "uuid": group if group and UUID_RE.fullmatch(group) else new_uuid(), "as": as_name}
        self.raw(identifier, {"GroupingIdentifier": block["uuid"], "WFControlFlowMode": 0, **fields})
        self._open_blocks.append(block)
        if as_name:
            depth = sum(each["identifier"] in (EACH, COUNT) for each in self._open_blocks)
            self.refs[as_name] = variable_ref(("Repeat Item" if identifier == EACH else "Repeat Index") + (" %d" % depth if depth > 1 else ""))
        return block["uuid"]

    def _part(self, identifier, mode, group=None, fields=None, as_name=None):
        """Add the next part of the open block with this name, or of the innermost one."""
        block = next((b for b in reversed(self._open_blocks) if group in (None, b["name"], b["uuid"])), None)
        if block is None:
            raise SpecError("there is no open block%s to continue or close here." % (' called "%s"' % group if group else ""))
        if identifier not in (None, block["identifier"]):
            raise SpecError("the open block here is a %s. Close it first." % BLOCKS[block["identifier"]])
        self.raw(block["identifier"], {"GroupingIdentifier": block["uuid"], "WFControlFlowMode": mode, **(fields or {})}, as_name)
        if mode == 2:
            self._open_blocks.remove(block)
            self.refs.pop(block["as"], None)

    def if_begin(self, input=None, condition=100, compare=None, group=None):
        code = self._condition(condition)
        if code == 1002:  # seen on an iPhone: "Please choose a value for each parameter in this action"
            raise SpecError('"is today" stops the shortcut on newer iOS versions. Write both dates as text with two Format Date '
                            'actions (is.workflow.actions.format.date, yyyy-MM-dd), one of them for {now}, and compare the texts with "is".')
        comparison = self._comparison(code, compare)
        return self._open(IF, {"WFInput": self._as_kind(input, comparison), "WFCondition": code, **comparison}, group)

    def _as_kind(self, value, comparison):
        """The input of an If, marked as the kind of value it is compared with, like the app does.

        Without the mark an iPhone does not know how to compare a dictionary value or a downloaded page, and stops with
        "Please choose a value for each parameter in this action".
        """
        kind = ("WFStringContentItem" if "WFConditionalActionString" in comparison else
                "WFNumberContentItem" if "WFNumberValue" in comparison else None)
        field = self._input(value) if kind and isinstance(value, (str, int, float)) else None
        if not field:
            return value
        return attachment({**field["Value"], "Aggrandizements": [{"Type": "WFCoercionVariableAggrandizement", "CoercionItemClass": kind}]})

    def _comparison(self, code, compare):
        if compare is None:
            return {}
        if code == 1003:
            if not isinstance(compare, list) or len(compare) != 2:
                raise SpecError('"is between" compares with two values, such as [1, 10].')
            return {"WFNumberValue": compare[0], "WFAnotherNumber": compare[1]}
        if code in (1000, 1001):
            return {"WFDuration": compare}
        return {"WFNumberValue" if code in (0, 1, 2, 3) or is_number(compare) else "WFConditionalActionString": compare}

    def otherwise(self, group=None):
        self._part(IF, 1, group)

    def if_end(self, group=None, as_name=None):
        self._part(IF, 2, group, as_name=as_name)

    def menu_begin(self, items, group=None, prompt=None):
        return self._open(MENU, {"WFMenuPrompt": prompt, "WFMenuItems": items}, group)

    def menu_case(self, title, group=None):
        fields, written = {"WFMenuItemTitle": title}, self._text(title)
        if written != title:
            fields = {"WFMenuItemTitle": written}
        if isinstance(written, dict):
            fields = {"WFMenuItemTitle": spell_out(written["Value"]), "WFMenuItemAttributedTitle": written["Value"]}
        self._part(MENU, 1, group, fields)

    def menu_end(self, group=None, as_name=None):
        self._part(MENU, 2, group, as_name=as_name)

    def repeat_count_begin(self, count, group=None, as_name=None):
        return self._open(COUNT, {"WFRepeatCount": count}, group, as_name)

    def repeat_each_begin(self, input, group=None, as_name=None):
        return self._open(EACH, {"WFInput": input}, group, as_name)

    def control_end(self, identifier=None, group=None, as_name=None):
        self._part(identifier, 2, group, as_name=as_name)

    # .................................................. short forms for Python scripts

    def comment(self, text):
        return self.raw(A + "comment", {"WFCommentActionText": text})

    def set_variable(self, name, input=None):
        return self.raw(A + "setvariable", {"WFVariableName": name, "WFInput": input})

    def replace_text(self, input, find, replace="", case_sensitive=False, regex=False, as_name=None):
        return self.raw(A + "text.replace", {
            "WFInput": input, "WFReplaceTextFind": find, "WFReplaceTextReplace": replace,
            "WFReplaceTextCaseSensitive": case_sensitive, "WFReplaceTextRegularExpression": regex}, as_name)

    # .................................................. the file

    def to_plist(self):
        return {
            "WFWorkflowActions": self.actions,
            "WFWorkflowClientVersion": self.client_version,
            "WFWorkflowHasOutputFallback": self.has_output_fallback,
            "WFWorkflowHasShortcutInputVariables": self.has_input_variables or any(
                ref["Type"] == "ExtensionInput" for ref in references(self.actions)),
            "WFWorkflowIcon": self.icon,
            "WFWorkflowImportQuestions": self.import_questions,
            "WFWorkflowInputContentItemClasses": self.input_classes,
            "WFWorkflowMinimumClientVersion": self.minimum_client_version,
            "WFWorkflowMinimumClientVersionString": str(self.minimum_client_version),
            "WFWorkflowOutputContentItemClasses": self.output_classes,
            "WFWorkflowTypes": self.types,
        }

    def dump(self, path, fmt=plistlib.FMT_BINARY):
        with open(path, "wb") as f:
            plistlib.dump(self.to_plist(), f, fmt=fmt)
