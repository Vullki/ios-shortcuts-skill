#!/usr/bin/env python3
"""Tests for the list of actions that inspect_shortcut.py prints.

    python tests/test_inspect.py
"""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from paths import SKILL
from build_shortcut import build
import inspect_shortcut
from shortcut_lib import load_shortcut


class Inspect(unittest.TestCase):
    def shown(self, *steps, **settings):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "My Test.shortcut")
            build({"name": "x", "actions": list(steps), **settings}).dump(path)
            said = StringIO()
            with patch.object(sys, "argv", ["inspect_shortcut.py", str(path)]), redirect_stdout(said):
                inspect_shortcut.main()
        return said.getvalue()

    def lines(self, *steps, **settings):
        """The list of actions without the settings above it."""
        return self.shown(*steps, **settings).split("\n\n", 1)[1].rstrip("\n").split("\n")

    def test_actions_have_their_names_from_the_app_and_blocks_are_indented(self):
        self.assertEqual(self.lines(
            {"do": "getclipboard", "as": "clip"},
            {"do": "if", "input": "{clip}", "condition": "contains", "compare": "cat 🐈"},
            {"do": "show", "text": "Found: {clip}"},
            {"do": "else"},
            {"do": "repeat", "count": 2, "as": "round"},
            {"do": "show", "text": "{round}"},
            {"do": "endrepeat"},
            {"do": "endif", "as": "result"}), [
                "  0. Get Clipboard (getclipboard) -> clip",
                "  1. If (conditional)",
                "       WFInput = <clip as String>",
                "       WFCondition = 99 (contains)",
                "       WFConditionalActionString = 'cat 🐈'",
                "  2.   Show Content (showresult)",
                "         Text = 'Found: <clip>'",
                "  3. Otherwise",
                "  4.   Repeat (repeat.count)",
                "         WFRepeatCount = 2",
                "  5.     Show Content (showresult)",
                "           Text = '<var:Repeat Index>'",
                "  6.   End Repeat",
                "  7. End If -> result"])

    def test_menus(self):
        self.assertEqual(self.lines(
            {"do": "menu", "prompt": "Which?", "items": ["Tea", "Hot {input}"]},
            {"do": "case", "title": "Tea"}, {"do": "case", "title": "Hot {input}"}, {"do": "endmenu"}), [
                "  0. Choose from Menu (choosefrommenu)",
                "       WFMenuPrompt = 'Which?'",
                "       WFMenuItems = ['Tea', 'Hot <Shortcut Input>']",
                "  1. Case 'Tea'",
                "  2. Case 'Hot <Shortcut Input>'",
                "  3. End Menu"])

    def test_dictionaries_and_lists_read_like_json(self):
        shown = self.shown({"do": "getclipboard", "as": "clip"}, {
            "do": "download", "url": "https://example.com", "json": {
                "text": "{clip}", "count": 3, "on": True, "tags": ["a", "{clip}"], "from": {"app": "x"}}})
        self.assertIn("WFJSONValues = {'text': '<clip>', 'count': 3, 'on': True, 'tags': ['a', '<clip>'], 'from': {'app': 'x'}}", shown)

    def test_settings_that_matter_to_a_person(self):
        shown = self.shown({"do": "text", "text": "Sam", "importQuestion": "What is your name?"}, {"do": "comment", "text": "hi"},
                           types=["ActionExtension"], inputClasses=["WFURLContentItem", "WFStringContentItem"])
        self.assertIn("Name: My Test (from the file name)", shown)
        self.assertIn("Share sheet: yes, for URL, String", shown)
        self.assertIn("Asks while installing: 'What is your name?' (fills action 0)", shown)
        self.assertIn("Actions: 2", shown)
        plain = self.shown({"do": "comment", "text": "hi"})
        self.assertIn("Share sheet: no", plain)
        self.assertNotIn("Asks while installing", plain)

    def test_whether_an_iphone_takes_the_file(self):
        self.assertIn("Signed: no", self.shown({"do": "comment", "text": "hi"}))
        said = StringIO()
        signed = os.path.join(SKILL, "examples", "Open First URL in Clipboard.shortcut")
        with patch.object(sys, "argv", ["inspect_shortcut.py", signed]), redirect_stdout(said):
            inspect_shortcut.main()
        self.assertIn("Signed: yes", said.getvalue())

    def test_settings_of_the_editor_are_left_out(self):
        self.assertNotIn("ShowHeaders", self.shown({"do": "download", "url": "https://example.com", "headers": {"X-Key": "1"}}))

    def test_an_editable_copy_goes_into_a_new_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            path, copy = Path(folder, "My Test.shortcut"), Path(folder, "copy", "here", "My Test.unsigned.shortcut")
            build({"name": "x", "actions": [{"do": "show", "text": "Hi"}]}).dump(path)
            with patch.object(sys, "argv", ["inspect_shortcut.py", str(path), "--extract", str(copy)]), redirect_stdout(StringIO()):
                inspect_shortcut.main()
            self.assertEqual(load_shortcut(copy), load_shortcut(path))

    def test_details_of_a_variable(self):
        def part(offset, **extra):
            return {"{%d, 1}" % offset: {"Type": "Variable", "VariableName": "it", "Aggrandizements": [extra]}}

        text = {"Value": {"string": "\ufffc \ufffc \ufffc \ufffc", "attachmentsByRange": {
            **part(0, Type="WFPropertyVariableAggrandizement", PropertyName="City"),
            **part(2, Type="WFDictionaryValueVariableAggrandizement", DictionaryKey="a.b"),
            **part(4, Type="WFCoercionVariableAggrandizement", CoercionItemClass="WFNumberContentItem"),
            **part(6, Type="WFDateFormatVariableAggrandizement", WFDateFormatStyle="Custom", WFDateFormat="yyyy")}},
            "WFSerializationType": "WFTextTokenString"}
        shown = self.shown({"do": "raw", "identifier": "is.workflow.actions.gettext", "parameters": {"WFTextActionText": text}})
        self.assertIn("'<var:it.City> <var:it[a.b]> <var:it as Number> <var:it as yyyy>'", shown)

    def test_the_current_date_has_its_name_from_the_app(self):
        self.assertIn("       Text = 'At <Current Date>'", self.lines({"do": "show", "text": "At {now}"}))

    def test_conditions_of_a_find_action_in_words(self):
        self.assertEqual(self.lines({"do": "raw", "identifier": "is.workflow.actions.filter.calendarevents", "as": "Events", "parameters": {
            "WFContentItemFilter": [["Start Date", "is in the next", [7, "days"]], ["Title", "contains", "{input}"], ["Calendar", "is", "Work"]]}}),
            ["  0. Find Calendar Events (filter.calendarevents) -> Events",
             "       WFContentItemFilter = Start Date is in the next 7 days and Title contains '<Shortcut Input>' and Calendar is 'Work'"])
        self.assertIn("       WFContentItemFilter = Due Date is today or Is Completed is False", self.lines(
            {"do": "raw", "identifier": "is.workflow.actions.filter.reminders", "parameters": {
                "WFContentItemFilter": {"any": [["Due Date", "is today"], ["Is Completed", "is", False]]}}}))

    def test_an_if_with_several_conditions_in_words(self):
        given = {"Type": "Variable", "Variable": {"Value": {"Type": "ExtensionInput"}, "WFSerializationType": "WFTextTokenAttachment"}}
        both = {"WFSerializationType": "WFContentPredicateTableTemplate", "Value": {"WFActionParameterFilterPrefix": 1, "WFActionParameterFilterTemplates": [
            {"WFInput": given, "WFCondition": 99, "WFConditionalActionString": "cat"}, {"WFInput": given, "WFCondition": 100},
            {"WFInput": given, "WFCondition": 2, "WFNumberValue": "3"}]}}
        self.assertEqual(list(inspect_shortcut.action_lines([
            {"WFWorkflowActionIdentifier": "is.workflow.actions.conditional", "WFWorkflowActionParameters": {"WFControlFlowMode": 0, "WFConditions": both}}])),
            ["  0. If (conditional)",
             "       WFConditions = <Shortcut Input> contains 'cat' and <Shortcut Input> has any value and <Shortcut Input> is greater than 3"])

    def test_find_actions_of_older_versions(self):
        rows = [{"Property": "Start Date", "Operator": 1000, "Number": 14, "Unit": 16, "VariableOverrides": {}, "Bounded": True},
                {"Property": "Title", "Operator": 99, "VariableOverrides": {"stringValue": {"Value": {"Type": "Ask"}, "WFSerializationType": "WFTextTokenAttachment"}}}]
        table = {"WFSerializationType": "WFContentPredicateTableTemplate", "Value": {"WFActionParameterFilterPrefix": 1, "WFActionParameterFilterTemplates": rows}}
        self.assertEqual(str(inspect_shortcut.plain(table)), "Start Date is in the next 14 days and Title contains <Ask>")

    def test_an_amount_with_its_unit(self):
        self.assertIn("       WFDuration = 5 min", self.lines({"do": "raw", "identifier": "is.workflow.actions.adjustdate", "parameters": {
            "WFDate": "{now}", "WFAdjustOperation": "Add", "WFDuration": {"amount": 5, "unit": "min"}}}))

    def test_who_gets_a_message(self):
        to = "       WFSendMessageActionRecipients = "
        self.assertIn(to + "['+15555550100', 'ada@example.com']",
                      self.lines({"do": "sendmessage", "recipients": ["+15555550100", "ada@example.com"], "content": "Hi"}))
        self.assertIn(to + "['+15555550100']", self.lines({"do": "sendmessage", "app": "WhatsApp", "recipients": "+15555550100", "content": "Hi"}))
        card = {"Value": {"WFContactFieldValues": [{"WFContactData": b"BEGIN:VCARD\nFN:Ada Lovelace\nTEL;type=HOME:555 0100\nEMAIL:ada@example.com\nEND:VCARD"}]},
                "WFSerializationType": "WFContactFieldValue"}
        self.assertIn(to + "['Ada Lovelace (555 0100, ada@example.com)']", self.lines(
            {"do": "raw", "identifier": "is.workflow.actions.sendmessage", "parameters": {"WFSendMessageActionRecipients": card}}))

    def test_actions_of_other_apps_keep_their_whole_identifier(self):
        self.assertEqual(self.lines({"do": "raw", "identifier": "com.example.app.DoIt", "parameters": {"count": 2}}),
                         ["  0. com.example.app.DoIt", "       count = 2"])


if __name__ == "__main__":
    unittest.main()
