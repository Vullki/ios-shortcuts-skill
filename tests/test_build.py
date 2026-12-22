#!/usr/bin/env python3
"""Tests for build_shortcut.py and the builder in shortcut_lib.py.

    python tests/test_build.py

The shapes these tests expect are the ones that shortcuts made in the app contain.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

from paths import SCRIPTS
from build_shortcut import VERBS, build, safe_filename
from shortcut_lib import A, ShortcutBuilder, SpecError, action_output_ref, load_shortcut
from validate_shortcut import validate

PH = "\ufffc"
CLIP = {"do": "getclipboard", "as": "clip"}
SHOW = {"do": "show", "text": "Done"}


def raw(name, **parameters):
    return {"do": "raw", "identifier": A + name, "parameters": parameters}


def att(ref):
    return {"Value": ref, "WFSerializationType": "WFTextTokenAttachment"}


def tok(text, **ranges):
    return {"Value": {"string": text, "attachmentsByRange": {"{%s, 1}" % k[1:]: v for k, v in ranges.items()}},
            "WFSerializationType": "WFTextTokenString"}


def var(name):
    return {"Type": "Variable", "VariableName": name}


INPUT = {"Type": "ExtensionInput"}


class BuildCase(unittest.TestCase):
    def plist(self, *steps, **root):
        return build(dict({"name": "Test", "actions": list(steps)}, **root)).to_plist()

    def actions(self, *steps):
        """(short identifier, fields) of every action that a spec becomes."""
        return [(a["WFWorkflowActionIdentifier"].replace(A, ""), a["WFWorkflowActionParameters"])
                for a in self.plist(*steps)["WFWorkflowActions"]]

    def last(self, *steps):
        return self.actions(*steps)[-1][1]

    def output(self, action, name):
        """The variable that stands for the output of a built action."""
        return {"Type": "ActionOutput", "OutputUUID": action[1]["UUID"], "OutputName": name}

    def assertRefused(self, pattern, *steps, **root):
        with self.assertRaisesRegex(SpecError, pattern):
            self.plist(*steps, **root)

    def assertClean(self, *steps, **root):
        found = validate(self.plist(*steps, **root))
        self.assertEqual([found.codes("error"), found.codes("warning")], [[], []])


class Texts(BuildCase):
    def test_a_variable_inside_a_text(self):
        clip, show = self.actions(CLIP, {"do": "show", "text": "🎉 {clip}!"})
        self.assertEqual(show[1]["Text"], tok("🎉 " + PH + "!", _3=self.output(clip, "clip")))  # an emoji counts as 2

    def test_text_without_variables_stays_text(self):
        self.assertEqual(self.last({"do": "show", "text": "Done"})["Text"], "Done")
        self.assertEqual(self.last({"do": "show", "text": 42})["Text"], "42")

    def test_braces_that_hold_no_name_stay(self):
        for text in ('{"a": {"b": 1}}', "a{1,3}", "{}", "if (x) { y }", "{{ y }}"):
            self.assertEqual(self.last({"do": "show", "text": text})["Text"], text)

    def test_double_braces_show_the_braces(self):
        self.assertEqual(self.last(CLIP, {"do": "show", "text": "Write {{clip}} here"})["Text"], "Write {clip} here")
        self.assertEqual(self.last(CLIP, {"do": "show", "text": "{{{clip}}}"})["Text"], "{{clip}}")

    def test_an_unknown_name_stops_the_build(self):
        self.assertRefused(r"actions\[1\] \(show\).*\{clp\}.*\{\{clp\}\}", CLIP, {"do": "show", "text": "Hi {clp}"})
        self.assertRefused(r"\{later\}", {"do": "show", "text": "{later}"}, {"do": "getclipboard", "as": "later"})

    def test_names_in_any_language(self):
        clip, show = self.actions({"do": "getclipboard", "as": "الاسم"}, {"do": "show", "text": "{الاسم}"})
        self.assertEqual(show[1]["Text"], tok(PH, _0=self.output(clip, "الاسم")))
        self.assertRefused("المبلغ", {"do": "show", "text": "{المبلغ}"})

    def test_scripts_and_patterns_keep_their_braces(self):
        script = "tell application {frontAppName} to {quit}"
        self.assertEqual(self.last(raw("runapplescript", Script=script))["Script"], script)
        self.assertEqual(self.last(raw("text.match", text="{input}", WFMatchTextPattern="\\p{L}{a}"))["WFMatchTextPattern"], "\\p{L}{a}")
        clip, run = self.actions(CLIP, raw("runshellscript", Script="echo {clip}"))
        self.assertEqual(run[1]["Script"], tok("echo " + PH, _5=self.output(clip, "clip")))

    def test_shortcut_input(self):
        plist = self.plist({"do": "show", "text": "Got {input}"})
        self.assertEqual(plist["WFWorkflowActions"][0]["WFWorkflowActionParameters"]["Text"], tok("Got " + PH, _4=INPUT))
        self.assertTrue(plist["WFWorkflowHasShortcutInputVariables"])
        self.assertFalse(self.plist(SHOW)["WFWorkflowHasShortcutInputVariables"])

    def test_variables_made_with_set_variable(self):
        steps = self.actions(CLIP, {"do": "setvar", "name": "My Total", "input": "{clip}"}, {"do": "show", "text": "Total: {My Total}"})
        self.assertEqual(steps[2][1]["Text"], tok("Total: " + PH, _7=var("My Total")))
        self.assertEqual(self.last({"do": "show", "text": "$var:Elsewhere"})["Text"], tok(PH, _0=var("Elsewhere")))
        self.assertRefused(r"\{Name\}", {"do": "show", "text": "Hello $var:Name"})


class Fields(BuildCase):
    """raw writes every field in the shape that find_action.py names."""

    def test_a_variable(self):
        for written, ref in (("$input", INPUT), ("{input}", INPUT), ("$var:Total", var("Total"))):
            self.assertEqual(self.last(raw("setclipboard", WFInput=written))["WFInput"], att(ref))
        clip, copy = self.actions(CLIP, raw("setclipboard", WFInput="{clip}"))
        self.assertEqual(copy[1]["WFInput"], att(self.output(clip, "clip")))

    def test_what_is_not_a_variable_gets_an_action_that_holds_it(self):
        for value, action, field, stored, name in (
                ("Hello", "gettext", "WFTextActionText", "Hello", "Text"), (5, "number", "WFNumberActionNumber", 5, "Number"),
                (["a", "b"], "list", "WFItems", ["a", "b"], "List")):
            holder, copy = self.actions(raw("setclipboard", WFInput=value))
            self.assertEqual((holder[0], holder[1][field]), (action, stored))
            self.assertEqual(copy[1]["WFInput"], att(self.output(holder, name)))
        holder, copy = self.actions(raw("setclipboard", WFInput={"a": "b"}))
        self.assertEqual((holder[0], copy[1]["WFInput"]), ("dictionary", att(self.output(holder, "Dictionary"))))
        clip, holder, copy = self.actions(CLIP, raw("setclipboard", WFInput="Hello {clip}"))
        self.assertEqual(holder[1]["WFTextActionText"], tok("Hello " + PH, _6=self.output(clip, "clip")))

    def test_text_or_variable(self):
        self.assertEqual(self.last(raw("openurl", WFInput="https://vullki.com"))["WFInput"], "https://vullki.com")
        self.assertEqual(self.last(raw("openurl", WFInput="{input}"))["WFInput"], att(INPUT))
        self.assertEqual(self.last(raw("openurl", WFInput="https://{input}"))["WFInput"], tok("https://" + PH, _8=INPUT))

    def test_numbers(self):
        for written, stored in ((3, 3), (1.5, 1.5), ("3", 3), ("1.5", 1.5), ("{input}", att(INPUT))):
            self.assertEqual(self.last(raw("delay", WFDelayTime=written))["WFDelayTime"], stored)
        for written in ("three", "{input} s", True):
            self.assertRefused("not a number", raw("delay", WFDelayTime=written))

    def test_switches(self):
        self.assertIs(self.last(raw("notification", WFNotificationActionBody="Hi", WFNotificationActionSound=False))
                      ["WFNotificationActionSound"], False)
        self.assertRefused("true or false", raw("notification", WFNotificationActionBody="Hi", WFNotificationActionSound="yes"))

    def test_dictionaries(self):
        items = self.last(raw("dictionary", WFItems={"to": "{input}", "n": 2, "ok": True, "tags": ["a", 1], "in": {"x": "y"}}))["WFItems"]
        self.assertEqual(items["WFSerializationType"], "WFDictionaryFieldValue")
        self.assertEqual([(i["WFKey"], i["WFItemType"], i["WFValue"]) for i in items["Value"]["WFDictionaryFieldValueItems"]], [
            (tok("to"), 0, tok(PH, _0=INPUT)),
            (tok("n"), 3, tok("2")),
            (tok("ok"), 4, {"Value": True, "WFSerializationType": "WFNumberSubstitutableState"}),
            (tok("tags"), 2, {"Value": ["a", {"WFItemType": 3, "WFValue": tok("1")}], "WFSerializationType": "WFArrayParameterState"}),
            (tok("in"), 1, {"Value": {"Value": {"WFDictionaryFieldValueItems": [{"WFKey": tok("x"), "WFItemType": 0, "WFValue": tok("y")}]},
                                      "WFSerializationType": "WFDictionaryFieldValue"}, "WFSerializationType": "WFDictionaryFieldValue"})])
        self.assertRefused("JSON object", raw("dictionary", WFItems="{input}"))
        self.assertRefused("null", raw("dictionary", WFItems={"a": None}))

    def test_a_number_in_a_dictionary_that_comes_from_a_variable(self):
        items = self.last(raw("dictionary", WFItems={"n": {"WFItemType": 3, "WFValue": "{input}"}}))["WFItems"]
        self.assertEqual(items["Value"]["WFDictionaryFieldValueItems"],
                         [{"WFKey": tok("n"), "WFItemType": 3, "WFValue": tok(PH, _0=INPUT)}])

    def test_lists(self):
        self.assertEqual(self.last(raw("list", WFItems=["one", "Hi {input}", 3]))["WFItems"],
                         ["one", {"WFItemType": 0, "WFValue": tok("Hi " + PH, _3=INPUT)}, "3"])

    def test_amounts(self):
        def amount(value):
            return self.last(raw("adjustdate", WFDate="{input}", WFDuration=value))["WFDuration"]
        self.assertEqual(amount({"amount": 5, "unit": "days"}),
                         {"Value": {"Magnitude": "5", "Unit": "days"}, "WFSerializationType": "WFQuantityFieldValue"})
        self.assertEqual(amount({"amount": "{input}", "unit": "days"})["Value"]["Magnitude"], INPUT)
        self.assertRefused('"amount".*"unit"', raw("adjustdate", WFDate="{input}", WFDuration=5))

    def test_units_in_words(self):
        self.assertEqual(self.last(raw("adjustdate", WFDuration={"amount": 5, "unit": "minutes"}))["WFDuration"]["Value"]["Unit"], "min")
        self.assertEqual(self.last(raw("adjustdate", WFDuration={"amount": 1, "unit": "second"}))["WFDuration"]["Value"]["Unit"], "sec")
        self.assertEqual(self.last(raw("adjustdate", WFDuration={"amount": 1, "unit": "day"}))["WFDuration"]["Value"]["Unit"], "days")
        made = self.last(raw("measurement.create", WFMeasurementUnitType="Duration", WFMeasurementUnit={"amount": 90, "unit": "seconds"}))
        self.assertEqual(made["WFMeasurementUnit"]["Value"]["Unit"], "s")  # a measurement writes seconds in another way than a date does

    def test_the_unit_to_convert_to(self):
        def unit(**parameters):
            return self.last(CLIP, raw("measurement.convert", WFInput="{clip}", **parameters))
        self.assertEqual(unit(WFMeasurementUnit="km")["WFMeasurementUnit"], {"WFNSUnitSymbol": "km", "WFNSUnitType": "Length"})
        warm = unit(WFMeasurementUnitType="Temperature", WFMeasurementUnit="°F")
        self.assertEqual(warm["WFMeasurementUnit"], {"WFNSUnitSymbol": "°F", "WFNSUnitType": "Temperature"})
        for written, symbol, kind in (("miles", "mi", "Length"), ("celsius", "°C", "Temperature"), ("Pounds", "lb", "Mass"), ("mph", "mph", "Speed")):
            made = unit(WFMeasurementUnit=written)
            self.assertEqual(made["WFMeasurementUnit"], {"WFNSUnitSymbol": symbol, "WFNSUnitType": kind})
            self.assertEqual(made["WFMeasurementUnitType"], kind)  # without it the app takes Length
        self.assertEqual(unit(WFMeasurementUnit="{clip}")["WFMeasurementUnit"]["WFSerializationType"], "WFTextTokenAttachment")

    def test_a_unit_that_cannot_be_right(self):
        clip = dict(WFInput="{clip}")
        self.assertRefused('"cubits" is not a unit', CLIP, raw("measurement.convert", WFMeasurementUnit="cubits", **clip))
        self.assertRefused("km.*Length.*not.*Mass", CLIP, raw("measurement.convert", WFMeasurementUnitType="Mass", WFMeasurementUnit="km", **clip))

    def test_a_converted_measurement_passes_the_check(self):
        self.assertClean({"do": "ask", "prompt": "Miles?", "inputType": "Number", "as": "miles"},
                         {"do": "raw", "identifier": A + "measurement.create", "as": "distance",
                          "parameters": {"WFMeasurementUnitType": "Length", "WFMeasurementUnit": {"amount": "{miles}", "unit": "miles"}}},
                         {"do": "raw", "identifier": A + "measurement.convert", "as": "result",
                          "parameters": {"WFInput": "{distance}", "WFMeasurementUnit": "km"}}, {"do": "show", "text": "{result}"})

    def test_recipients(self):
        def to(value):
            return self.last(raw("sendmessage", WFSendMessageActionRecipients=value))["WFSendMessageActionRecipients"]
        phone = {"EntryType": 1, "SerializedEntry": {"link.contentkit.phonenumber": "+15555550100"}}
        mail = {"EntryType": 2, "SerializedEntry": {"link.contentkit.emailaddress": "a@example.com"}}
        self.assertEqual(to("+15555550100"), {"Value": {"WFContactFieldValues": [phone]}, "WFSerializationType": "WFContactFieldValue"})
        self.assertEqual(to(["+15555550100", "a@example.com"])["Value"]["WFContactFieldValues"], [phone, mail])
        self.assertEqual(to("{input}"), att(INPUT))
        self.assertRefused("alone", raw("sendmessage", WFSendMessageActionRecipients=["{input}", "a@example.com"]))

    def test_a_default_answer_goes_into_the_field_of_its_kind(self):
        """The app keeps the default of a number, a link and a date apart, and shows nothing when it is in the field for texts."""
        for kind, field, default in (
                (None, "WFAskActionDefaultAnswer", "Rome"), ("Text", "WFAskActionDefaultAnswer", "Rome"),
                ("Number", "WFAskActionDefaultAnswerNumber", 5), ("URL", "WFAskActionDefaultAnswerURL", "https://example.com"),
                ("Date", "WFAskActionDefaultAnswerDate", "tomorrow"), ("Time", "WFAskActionDefaultAnswerTime", "9:00"),
                ("Date and Time", "WFAskActionDefaultAnswerDateAndTime", "tomorrow at 9:00")):
            step = {"do": "ask", "prompt": "?", "default": default, **({"inputType": kind} if kind else {})}
            with self.subTest(kind=kind):
                fields = self.actions(step)[0][1]
                self.assertEqual({key: value for key, value in fields.items() if "Default" in key}, {field: default})

    def test_whatsapp_messages(self):
        def step(recipients, app="WhatsApp"):
            return {"do": "sendmessage", "app": app, "recipients": recipients, "content": "Hi {input}"}
        fields = self.last(step(["+1 (555) 555-0100", "+44 7700 900123"]))
        self.assertEqual(fields["IntentAppDefinition"]["BundleIdentifier"], "net.whatsapp.WhatsApp")
        self.assertEqual(fields["WFSendMessageContent"], tok("Hi " + PH, _3=INPUT))
        cards = fields["WFSendMessageActionRecipients"]["Value"]["WFContactFieldValues"]
        self.assertEqual([(card["WFContactMultivalue"], card["WFContactProperty"]) for card in cards], [(0, 3), (0, 3)])
        self.assertIn(b"\r\nTEL;TYPE=CELL:+15555550100\r\nEND:VCARD\r\n", cards[0]["WFContactData"])
        self.assertIn(b"\r\nTEL;TYPE=CELL:+447700900123\r\n", cards[1]["WFContactData"])
        for other in ("{input}", "ada@example.com", "0555 555 010"):
            self.assertRefused("country code.*wa.me", step(other))
        self.assertRefused('"app" can only be "WhatsApp"', step("+15555550100", app="Signal"))

    def test_another_shortcut_by_name(self):
        fields = self.last(raw("runworkflow", WFWorkflow="Log Water"))
        self.assertEqual((fields["WFWorkflow"], fields["WFWorkflowName"]), ({"workflowName": "Log Water", "isSelf": False}, "Log Water"))

    def test_a_list_or_playlist_by_name(self):
        for parameters in ({"WFCalendarItemTitle": "Milk", "WFCalendarDescriptor": "Groceries"},):
            self.assertEqual(self.last(raw("addnewreminder", **parameters))["WFCalendarDescriptor"], "Groceries")
        clip, new = self.actions(CLIP, raw("addnewreminder", WFCalendarItemTitle="Milk", WFCalendarDescriptor="{clip}"))
        self.assertEqual(new[1]["WFCalendarDescriptor"], att(self.output(clip, "clip")))
        self.assertClean(raw("addnewreminder", WFCalendarItemTitle="Milk", WFCalendarDescriptor="Groceries"), SHOW)

    def test_an_action_of_an_apple_app_says_which_intent_it_is(self):
        note = {"do": "raw", "identifier": "com.apple.mobilenotes.SharingExtension", "parameters": {"WFCreateNoteInput": "Hi"}}
        made = self.plist(note)["WFWorkflowActions"][0]["WFWorkflowActionParameters"]
        self.assertEqual(made["AppIntentDescriptor"], {"TeamIdentifier": "0000000000", "BundleIdentifier": "com.apple.mobilenotes",
                                                       "Name": "Notes", "AppIntentIdentifier": "CreateNoteLinkAction"})
        note["parameters"]["AppIntentDescriptor"] = {"Name": "Mine"}
        made = self.plist(note)["WFWorkflowActions"][0]["WFWorkflowActionParameters"]
        self.assertEqual(made["AppIntentDescriptor"], {"Name": "Mine"})
        call = {"do": "raw", "identifier": "com.apple.mobilephone.call", "parameters": {"WFCallContact": "+15555550100"}}
        self.assertNotIn("AppIntentDescriptor", self.plist(call)["WFWorkflowActions"][0]["WFWorkflowActionParameters"])

    def test_a_field_with_a_picker_takes_text_or_one_variable(self):
        clip, new = self.actions(CLIP, raw("askllm", WFLLMPrompt="Hi", WFLLMModel="{clip}"))
        self.assertEqual(new[1]["WFLLMModel"], att(self.output(clip, "clip")))
        self.assertRefused("one variable alone", CLIP, raw("addnewreminder", WFCalendarItemTitle="Milk", WFCalendarDescriptor="My {clip} list"))
        self.assertRefused("one variable alone", CLIP, raw("getdirections", WFDestination="{clip}", WFGetDirectionsActionMode="by {clip}"))

    def test_choices(self):
        self.assertEqual(self.last(raw("text.changecase", text="{input}", WFCaseType="UPPERCASE"))["WFCaseType"], "UPPERCASE")
        self.assertEqual(self.last(raw("text.changecase", text="{input}", WFCaseType="{input}"))["WFCaseType"], att(INPUT))

    def test_values_in_the_shape_of_the_app_stay_as_they_are(self):
        for value in (att(INPUT), tok("Hi {x} " + PH, _7=INPUT)):
            self.assertEqual(self.last(raw("setclipboard", WFInput=value))["WFInput"], value)
        by_hand = {"Value": {"WFDictionaryFieldValueItems": [{"WFItemType": 0, "WFKey": "to", "WFValue": "Hi {input}"}]},
                   "WFSerializationType": "WFDictionaryFieldValue"}
        self.assertEqual(self.last(raw("dictionary", WFItems=by_hand))["WFItems"]["Value"]["WFDictionaryFieldValueItems"][0]["WFValue"],
                         tok("Hi " + PH, _3=INPUT))

    def test_the_current_date(self):
        now = {"Type": "CurrentDate"}
        self.assertEqual(self.last({"do": "text", "text": "At {now}"})["WFTextActionText"], tok("At " + PH, _3=now))
        self.assertEqual(self.last({"do": "setvar", "name": "Start", "input": "{now}"})["WFInput"], att(now))
        self.assertEqual(self.last({"do": "text", "text": "x", "as": "now"}, {"do": "setclipboard", "input": "{now}"})["WFInput"]["Value"]["Type"], "ActionOutput")

    def test_the_conditions_of_find_actions(self):
        def rows(what, *conditions):
            made = self.last(raw("filter." + what, WFContentItemFilter=list(conditions)))["WFContentItemFilter"]
            self.assertEqual(made["WFSerializationType"], "WFContentPredicateTableTemplate")
            self.assertEqual((made["Value"]["WFActionParameterFilterPrefix"], made["Value"]["WFContentPredicateBoundedDate"]), (1, False))
            return made["Value"]["WFActionParameterFilterTemplates"]

        def row(name, code, values, **fixed):
            return {"Property": name, "Operator": code, "Values": values, "Removable": True, **fixed}

        def chosen(value):
            return {"Enumeration": {"Value": value, "WFSerializationType": "WFStringSubstitutableState"}}
        self.assertEqual(
            rows("reminders", ["Is Completed", "is", False], ["List", "is", "Groceries"], ["Title", "contains", "{input}"], ["Due Date", "is today"],
                 ["Due Date", "is before", "{input}"], ["Due Date", "is between", ["{input}", "{input}"]]),
            [row("Is Completed", 4, {"Bool": False}), row("List", 4, chosen("Groceries")), row("Title", 99, {"String": tok(PH, _0=INPUT)}),
             row("Due Date", 1002, {}), row("Due Date", 0, {"Date": att(INPUT)}),
             row("Due Date", 1003, {"Date": att(INPUT), "AnotherDate": att(INPUT)})])
        self.assertEqual(
            rows("photos", ["Is a Screenshot", "is", True], ["Media Type", "is", "Image"], ["Width", "is", 1280], ["Creation Date", "is after", "{input}"]),
            [row("Is a Screenshot", 4, {"Bool": True, "Unit": 4}), row("Media Type", 4, {**chosen("Image"), "Unit": 4}),
             row("Width", 4, {"Number": "1280", "Unit": 4}), row("Creation Date", 2, {"Date": att(INPUT)})])
        self.assertEqual(
            rows("music", ["Play Count", "is greater than", "{input}"], ["Duration", "is greater than", [30, "seconds"]], ["Album", "is", "Kind of Blue"]),
            [row("Play Count", 2, {"Number": att(INPUT)}), row("Duration", 2, {"Number": "30", "Unit": 128}), row("Album", 4, {"String": "Kind of Blue"})])
        fixed = {"Bounded": True, "Removable": False}
        self.assertEqual(rows("calendarevents", ["Start Date", "is in the next", [7, "days"]], ["Calendar", "is", "Work"]),
                         [row("Start Date", 1000, {"Number": "7", "Unit": 16}, **fixed), row("Calendar", 4, chosen("Work"))])
        self.assertEqual(rows("health.quantity", ["Type", "is", "Steps"], ["Start Date", "is in the last", [2, "weeks"]]),
                         [row("Type", 4, chosen("Steps"), **fixed), row("Start Date", 1001, {"Number": "2", "Unit": 8192}, **fixed)])

    def test_any_condition_of_a_find_action_is_enough(self):
        made = self.last(raw("filter.reminders", WFContentItemFilter={"any": [["Due Date", "is today"], ["Due Date", "is before", "{input}"]]}))
        self.assertEqual(made["WFContentItemFilter"]["Value"]["WFActionParameterFilterPrefix"], 0)
        self.assertEqual(len(made["WFContentItemFilter"]["Value"]["WFActionParameterFilterTemplates"]), 2)

    def test_conditions_of_a_find_action_that_cannot_work(self):
        def refused(message, what, *conditions):
            self.assertRefused(message, raw("filter." + what, WFContentItemFilter=list(conditions)))
        refused('start with.*"Start Date"', "calendarevents", ["Title", "contains", "x"])
        refused('start with.*"Start Date"', "calendarevents", ["Start Date", "is after", "{input}"])
        refused('start with.*"Type".*"Start Date"', "health.quantity", ["Start Date", "is today"])
        refused("list of conditions", "photos", "Is a Screenshot")
        refused('"Title" needs a value', "reminders", ["Title", "contains"])
        refused("days, weeks", "reminders", ["Due Date", "is in the next", 7])
        refused("days, weeks", "reminders", ["Due Date", "is in the next", [7, "sols"]])
        refused("a variable", "reminders", ["Due Date", "is after", "tomorrow"])
        refused("two dates", "photos", ["Width", "is between", [1, 2]])

    def test_a_variable_with_a_detail_as_the_input_of_an_if(self):
        city = att({"Type": "ExtensionInput", "Aggrandizements": [{"Type": "WFPropertyVariableAggrandizement", "PropertyName": "City"}]})
        for given in (city, {"Type": "Variable", "Variable": city}):
            fields = self.actions({"do": "if", "input": given, "condition": "is", "compare": "Rome"}, {"do": "endif"})[0][1]
            self.assertEqual(fields["WFInput"], {"Type": "Variable", "Variable": city})

    def test_fields_and_actions_this_skill_does_not_know(self):
        fields = self.last({"do": "raw", "identifier": "com.example.App.DoItIntent",
                            "parameters": {"text": "Hi {input}", "count": 3, "place": {"name": "{input}"}}})
        self.assertEqual((fields["text"], fields["count"], fields["place"]), (tok("Hi " + PH, _3=INPUT), 3, {"name": tok(PH, _0=INPUT)}))


class Blocks(BuildCase):
    IF = {"do": "if", "input": "{clip}"}

    def test_the_parts_of_a_block_share_one_uuid(self):
        steps = [CLIP, dict(self.IF, group="a"), SHOW, {"do": "else", "group": "a"}, SHOW, {"do": "endif", "group": "a"},
                 dict(self.IF, group="a"), {"do": "endif", "group": "a"}]
        for step in (steps, [{k: v for k, v in s.items() if k != "group"} for s in steps]):
            groups = [fields["GroupingIdentifier"] for name, fields in self.actions(*step) if name == "conditional"]
            self.assertEqual([groups[0]] * 3, groups[:3])
            self.assertEqual(groups[3], groups[4])
            self.assertNotEqual(groups[0], groups[3])
            self.assertRegex(groups[0], r"^[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}$")
            self.assertClean(*step, SHOW)

    def test_parts_that_do_not_fit_are_refused(self):
        self.assertRefused("no open block", {"do": "endif"})
        self.assertRefused("no open block", CLIP, dict(self.IF, group="a"), {"do": "endif", "group": "b"})
        self.assertRefused("Repeat", {"do": "repeat", "count": 2}, {"do": "else"})
        self.assertRefused("menu", {"do": "menu", "items": ["a"]}, {"do": "endif"})

    def test_is_today_is_refused_because_an_iphone_stops_there(self):
        with self.assertRaisesRegex(SpecError, "is today.*Format Date"):
            build({"name": "x", "actions": [{"do": "if", "input": "{now}", "condition": "is today"}, {"do": "endif"}]})

    def test_conditions(self):
        def test(**step):
            fields = self.last(CLIP, dict(self.IF, **step))
            return {k: v for k, v in fields.items() if k not in ("UUID", "GroupingIdentifier", "WFControlFlowMode", "WFInput")}
        self.assertEqual(test(), {"WFCondition": 100})
        self.assertEqual(test(condition=99, compare="x"), {"WFCondition": 99, "WFConditionalActionString": "x"})
        self.assertEqual(test(condition="contains", compare="x"), {"WFCondition": 99, "WFConditionalActionString": "x"})
        self.assertEqual(test(condition="is", compare=3), {"WFCondition": 4, "WFNumberValue": 3})
        self.assertEqual(test(condition="is greater than", compare="{input}"), {"WFCondition": 2, "WFNumberValue": att(INPUT)})
        self.assertEqual(test(condition="is between", compare=[1, 10]), {"WFCondition": 1003, "WFNumberValue": 1, "WFAnotherNumber": 10})
        self.assertEqual(test(condition="is in the last", compare={"amount": 7, "unit": "days"})["WFDuration"]["Value"]["Unit"], "days")
        self.assertRefused("has any value", CLIP, dict(self.IF, condition="resembles"))
        self.assertRefused("two values", CLIP, dict(self.IF, condition="is between", compare=1))

    def test_the_input_of_an_if_is_wrapped(self):
        clip, check = self.actions(CLIP, self.IF)
        self.assertEqual(check[1]["WFInput"], {"Type": "Variable", "Variable": att(self.output(clip, "clip"))})

    def test_the_input_of_an_if_is_marked_as_what_it_is_compared_with(self):
        def kind(**step):
            return self.last(CLIP, dict(self.IF, **step))["WFInput"]["Variable"]["Value"].get("Aggrandizements")
        for step, name in (({"condition": "contains", "compare": "x"}, "String"), ({"condition": "is", "compare": "x"}, "String"),
                           ({"condition": "is", "compare": 3}, "Number"), ({"condition": "is greater than", "compare": "{clip}"}, "Number")):
            with self.subTest(step=step):
                self.assertEqual(kind(**step), [{"Type": "WFCoercionVariableAggrandizement", "CoercionItemClass": "WF%sContentItem" % name}])
        self.assertIsNone(kind())  # "has any value" works with everything

    def test_loops(self):
        steps = self.actions(CLIP, {"do": "repeateach", "input": "{clip}", "as": "line"},
                             {"do": "repeat", "count": "2", "as": "round"},
                             {"do": "show", "text": "{line}{round}{Repeat Index}"},
                             {"do": "endrepeat"}, {"do": "endrepeat", "as": "lines"}, {"do": "show", "text": "{lines}"})
        self.assertEqual(steps[1][1]["WFInput"], att(self.output(steps[0], "clip")))
        self.assertEqual(steps[2][1]["WFRepeatCount"], 2)
        self.assertEqual(steps[3][1]["Text"], tok(PH * 3, _0=var("Repeat Item"), _1=var("Repeat Index 2"), _2=var("Repeat Index")))
        self.assertEqual(steps[6][1]["Text"], tok(PH, _0=self.output(steps[5], "lines")))

    def test_the_item_of_a_loop_ends_with_the_loop(self):
        self.assertRefused("{line}", CLIP, {"do": "repeateach", "input": "{clip}", "as": "line"}, {"do": "endrepeat"},
                           {"do": "show", "text": "{line}"})

    def test_menus(self):
        steps = [CLIP, {"do": "menu", "prompt": "What now?", "items": ["Copy", "Open {clip}"]}, {"do": "case", "title": "Copy"}, SHOW,
                 {"do": "case", "title": "Open {clip}"}, SHOW, {"do": "endmenu"}]
        self.assertClean(*steps)
        done = self.actions(*steps)
        self.assertEqual(done[1][1]["WFMenuPrompt"], "What now?")
        self.assertEqual(done[2][1]["WFMenuItemTitle"], "Copy")
        self.assertEqual(done[4][1]["WFMenuItemTitle"], "Open clip")  # the app spells out the name of the variable here
        self.assertEqual(done[4][1]["WFMenuItemAttributedTitle"], done[1][1]["WFMenuItems"][1]["WFValue"]["Value"])


class Verbs(BuildCase):
    def test_every_verb_in_one_clean_shortcut(self):
        steps = [
            {"do": "comment", "text": "Every verb once"},
            {"do": "text", "text": "a posted: b", "as": "text"},
            {"do": "ask", "prompt": "How many, {text}?", "inputType": "Number", "default": 3, "as": "answer"},
            {"do": "calculate", "input": "{answer}", "operation": "*", "operand": 2, "as": "double"},
            {"do": "setvar", "name": "Total", "input": "{double}"},
            {"do": "getvar", "name": "Total", "as": "total"},
            {"do": "changecase", "input": "{text}", "case": "UPPERCASE", "as": "upper"},
            {"do": "replace", "input": "{upper}", "find": "A", "replace": "{text}", "as": "changed"},
            {"do": "url", "url": "https://api.example.com/{changed}", "as": "address"},
            {"do": "download", "url": "{address}", "headers": {"Authorization": "Bearer {text}"}, "json": {"n": 1}, "as": "reply"},
            {"do": "getdict", "input": "{reply}", "key": "data.{text}", "as": "value"},
            {"do": "detectlinks", "input": "{value}", "as": "links"},
            {"do": "firstitem", "input": "{links}", "as": "first"},
            {"do": "lastitem", "input": "{links}", "as": "last"},
            {"do": "if", "input": "{first}"},
            {"do": "openurl", "url": "{first}"},
            {"do": "else"},
            {"do": "alert", "title": "Nothing", "message": "No link in {value}", "cancel": True},
            {"do": "endif"},
            {"do": "repeateach", "input": "{links}", "as": "link"},
            {"do": "notify", "title": "Link", "body": "{link}", "sound": False},
            {"do": "endrepeat"},
            {"do": "repeat", "count": 2},
            {"do": "wait", "seconds": 0.5},
            {"do": "endblock"},
            {"do": "menu", "items": ["Send", "Look"]},
            {"do": "case", "title": "Send"},
            {"do": "sendmessage", "recipients": "+15555550100", "content": "Total: {total}"},
            {"do": "case", "title": "Look"},
            {"do": "quicklook", "input": "{reply}"},
            {"do": "endmenu"},
            CLIP,
            {"do": "setclipboard", "input": "{clip}"},
            {"do": "raw", "identifier": A + "vibrate"},
            {"do": "show", "text": "Done"},
        ]
        self.assertEqual({s["do"] for s in steps}, set(VERBS))
        self.assertClean(*steps)

    def test_requests(self):
        def request(**step):
            done = self.actions(dict({"do": "download", "url": "https://api.example.com"}, **step))
            return done[-1][1], done[:-1]
        self.assertEqual(request()[0]["WFHTTPMethod"], "GET")
        fields, _ = request(json={"a": 1}, headers={"X-Key": "1"})
        self.assertEqual((fields["WFHTTPMethod"], fields["WFHTTPBodyType"], fields["ShowHeaders"]), ("POST", "JSON", True))
        self.assertEqual(fields["WFJSONValues"]["WFSerializationType"], "WFDictionaryFieldValue")
        self.assertEqual(request(form={"a": "1"}, method="PUT")[0]["WFHTTPMethod"], "PUT")
        fields, before = request(body="[1, 2]")
        self.assertEqual((fields["WFHTTPBodyType"], before[0][1]["WFTextActionText"]), ("File", "[1, 2]"))
        self.assertEqual(fields["WFRequestVariable"], att(self.output(before[0], "Text")))
        self.assertRefused("one of", {"do": "download", "url": "https://api.example.com", "json": {}, "form": {}})

    def test_math(self):
        for sign, stored in (("+", "+"), ("-", "-"), ("*", "×"), ("/", "÷"), ("×", "×")):
            self.assertEqual(self.last({"do": "calculate", "input": "{input}", "operation": sign, "operand": 2})["WFMathOperation"], stored)

    def test_outputs_named_without_as(self):
        self.assertClean({"do": "getclipboard"}, {"do": "detectlinks", "input": "{Clipboard}"}, {"do": "firstitem", "input": "{URLs}"},
                         {"do": "lastitem", "input": "{URLs}"}, {"do": "show", "text": "{First Item} {Last Item}"})

    def test_items_of_a_list(self):
        for do, item in (("firstitem", "First Item"), ("lastitem", "Last Item")):
            self.assertEqual(self.last(CLIP, {"do": do, "input": "{clip}"})["WFItemSpecifier"], item)

    def test_mistakes_in_a_spec(self):
        self.assertRefused(r'actions\[0\] \(replace\).*needs "find"', {"do": "replace", "input": "{input}"})
        self.assertRefused(r'"txt".*text', {"do": "show", "txt": "Hi"})
        self.assertRefused(r'"shwo".*"show"', {"do": "shwo", "text": "Hi"})
        self.assertRefused("identifier", {"do": "raw"})
        self.assertRefused('"name"', SHOW, name="")
        self.assertRefused('"actions"', actions="show")
        self.assertRefused('"colour"', SHOW, colour="red")

    def test_a_question_on_import(self):
        plist = self.plist(raw("setclipboard", WFInput="x"),
                           {"do": "text", "text": "", "as": "key", "importQuestion": "Paste your API key"}, {"do": "show", "text": "{key}"})
        self.assertEqual(plist["WFWorkflowImportQuestions"], [{"ActionIndex": 2, "Category": "Parameter", "ParameterKey": "WFTextActionText",
                                                               "Text": "Paste your API key", "DefaultValue": ""}])

    def test_icons_by_name(self):
        def icon(**spec):
            return self.plist(SHOW, icon=spec)["WFWorkflowIcon"]
        self.assertEqual(icon(glyph="airplane", color="Blue"), {"WFWorkflowIconGlyphNumber": 59648, "WFWorkflowIconStartColor": 463140863})
        self.assertEqual(icon(glyph=59511)["WFWorkflowIconGlyphNumber"], 59511)
        self.assertEqual(icon(WFWorkflowIconStartColor=255)["WFWorkflowIconStartColor"], 255)
        for word, glyph in (("gym", "personLifting"), ("Coffee", "mug"), ("money", "dollarSign"), ("groceries", "groceryStore")):
            self.assertEqual(icon(glyph=word), icon(glyph=glyph), "an everyday word gets the glyph that fits")
        self.assertEqual(icon(glyph="note"), icon(glyph="Note"))
        self.assertNotEqual(icon(glyph="note"), icon(glyph="musicNote"), "a name goes before the words of other glyphs")
        self.assertRefused("airplane", SHOW, icon={"glyph": "airplan"})
        self.assertRefused("dollarSign", SHOW, icon={"glyph": "expensess"})
        self.assertRefused("purple", SHOW, icon={"color": "purpel"})


class Command(BuildCase):
    def run_build(self, spec, *options):
        """(exit code, printed text, files that were written) of the command, run in an empty folder."""
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "spec.json"), "w", encoding="utf-8") as file:
                json.dump(spec, file)
            run = subprocess.run([sys.executable, os.path.join(SCRIPTS, "build_shortcut.py"), "spec.json", *options], cwd=folder,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            files = {name: load_shortcut(os.path.join(folder, name)) for name in os.listdir(folder) if name != "spec.json"}
        return run.returncode, run.stdout.decode("utf-8"), files

    def test_it_writes_an_unsigned_file_and_names_the_next_step(self):
        code, said, files = self.run_build({"name": "What's my IP?", "actions": [SHOW]})
        self.assertEqual((code, list(files)), (0, ["What's my IP.unsigned.shortcut"]))
        self.assertIn('sign_shortcut.py "What\'s my IP.unsigned.shortcut"', said)

    def test_it_writes_nothing_when_the_check_finds_an_error(self):
        spec = {"name": "Test", "actions": [raw("runshellscript", Script="ls"), SHOW]}
        code, said, files = self.run_build(spec)
        self.assertEqual((code, files), (1, {}))
        self.assertIn("E_MACOS_ONLY", said)
        self.assertEqual(self.run_build(spec, "--target", "macos")[0], 0)
        self.assertEqual(self.run_build(spec, "--target", "both")[0], 1)

    def test_braces_written_on_purpose_need_no_warning(self):
        name = {"do": "text", "text": "x", "as": "one"}
        _, said, _ = self.run_build({"name": "Braces", "actions": [name, {"do": "show", "text": "{one} {{one}}"}]})
        self.assertNotIn("WARNING", said)

    def test_a_finding_for_both_platforms_is_shown_once(self):
        _, said, _ = self.run_build({"name": "Twice", "actions": [{"do": "text", "text": "Hi", "as": "greeting"}]}, "--target", "both")
        self.assertEqual(said.count("W_NO_VISIBLE_OUTPUT"), 1, said)

    def test_a_mistake_in_the_spec_is_one_plain_sentence(self):
        code, said, files = self.run_build({"name": "Test", "actions": [{"do": "show", "text": "{x}"}]})
        self.assertEqual((code, files), (1, {}))
        self.assertNotIn("Traceback", said)

    def test_one_seed_gives_one_file(self):
        spec, seed = {"name": "Test", "actions": [CLIP, SHOW]}, ("--seed", "6f2b1c4e-8a3d-4f5b-9c2d-7e1a6b0d4f38")
        self.assertEqual(self.run_build(spec, *seed), self.run_build(spec, *seed))
        self.assertNotEqual(self.run_build(spec), self.run_build(spec))

    def test_file_names(self):
        for name, file in (("What's my IP?", "What's my IP"), ("AC/DC", "AC-DC"), ("a <b> \"c\".", "a b c"), ("ملاحظة", "ملاحظة"), ("??", "Shortcut")):
            self.assertEqual(safe_filename(name), file)


class PythonCallers(BuildCase):
    """Scripts of your own can use ShortcutBuilder; these calls worked in 1.0 and keep working."""

    def test_the_calls_of_version_1(self):
        b = ShortcutBuilder("Test", client_version="3000", icon={"glyph": 61455, "color": 623456255}, input_classes=["WFStringContentItem"])
        b.comment("Notes")
        uuid = b.raw(A + "ask", {"WFAskActionPrompt": "Name?", "WFInputType": "Text"})
        b.refs["name"] = action_output_ref(uuid, "Provided Input")
        b.raw(A + "gettext", {"WFTextActionText": b._text("Hi {name}")}, "greeting")
        b.set_variable("Total", "{greeting}")
        group = b.menu_begin(["One", "Two"])
        b.actions[-1]["WFWorkflowActionParameters"]["WFMenuPrompt"] = "Which?"
        b.menu_case("One", group)
        check = b.if_begin("$var:Total", 8, "Hi")
        b.replace_text("{greeting}", "^Hi", "$1", regex=True, as_name="short")
        b.raw(A + "file.append", {"WFFilePath": "log.txt", "WFInput": b._text("#{short}")})
        b.otherwise(check)
        b.raw(A + "setclipboard", {"WFInput": b._input("{name}")})
        b.if_end(check)
        b.menu_case("Two", group)
        b.menu_end(group)
        b.raw(A + "exit", {})
        found = validate(b.to_plist())
        self.assertEqual(found.codes("error") + found.codes("warning"), [])
        self.assertEqual(len(b.actions), 15)


if __name__ == "__main__":
    unittest.main()
