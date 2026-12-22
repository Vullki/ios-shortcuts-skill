#!/usr/bin/env python3
"""Tests for apple_actions.py and find_action.py: Apple's action list and how an agent looks things up in it."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import apple_actions  # noqa: E402

A = "is.workflow.actions."


def find_action(*words):
    done = subprocess.run([sys.executable, os.path.join(HERE, "find_action.py"), *words],
                          capture_output=True, encoding="utf-8", timeout=60)
    return done.returncode, done.stdout + done.stderr


class Catalogue(unittest.TestCase):
    def test_every_action_the_builder_and_guides_rely_on_exists(self):
        for name in ("gettext", "showresult", "alert", "notification", "ask", "setvariable", "getvariable", "openurl",
                     "downloadurl", "previewdocument", "delay", "getvalueforkey", "getclipboard", "setclipboard",
                     "detect.link", "getitemfromlist", "text.changecase", "text.replace", "math", "sendmessage",
                     "conditional", "choosefrommenu", "repeat.count", "repeat.each", "exit", "output"):
            self.assertIn(A + name, apple_actions.ACTIONS)

    def test_every_field_says_what_it_takes(self):
        for ident, action in apple_actions.ACTIONS.items():
            for key, (label, kind) in action["fields"].items():
                self.assertTrue(isinstance(kind, list) or kind in apple_actions.TAKES, (ident, key, kind))

    def test_required_fields_are_real_fields(self):
        for ident, action in apple_actions.ACTIONS.items():
            for key in action.get("needs", []):
                self.assertIn(key, action["fields"], ident)

    def test_field_kind(self):
        self.assertEqual(apple_actions.field_kind(A + "setvariable", "WFInput"), "variable")
        self.assertEqual(apple_actions.field_kind(A + "repeat.count", "WFRepeatCount"), "bare number")
        self.assertIn("lowercase", apple_actions.field_kind(A + "text.changecase", "WFCaseType"))
        self.assertIsNone(apple_actions.field_kind(A + "setvariable", "Nonsense"))
        self.assertIsNone(apple_actions.field_kind("com.example.app.DoThing", "WFInput"))


class Suggestions(unittest.TestCase):
    def test_invented_names_lead_to_the_real_action(self):
        for invented, real in (("quicklook", "previewdocument"), ("detectdictionary", "detect.dictionary"),
                               ("replace", "text.replace"), ("getlatestphotos", "getlastphoto"),
                               ("showalert", "alert"), ("copytoclipboard", "setclipboard")):
            self.assertEqual(apple_actions.closest(A + invented), A + real, invented)

    def test_apple_intelligence_names_lead_to_the_real_action(self):
        self.assertTrue(apple_actions.closest(A + "summarizetext").endswith(".SummarizeTextIntent"))
        self.assertTrue(apple_actions.closest(A + "proofreadtext").endswith(".ProofreadIntent"))

    def test_nothing_close_gives_no_suggestion(self):
        self.assertIsNone(apple_actions.closest(A + "zzqqxx"))


class Search(unittest.TestCase):
    def first(self, words):
        return apple_actions.search(words)[0]

    def test_finds_an_action_by_its_name_in_the_app(self):
        self.assertEqual(self.first("quick look"), A + "previewdocument")
        self.assertEqual(self.first("Send Message"), A + "sendmessage")
        self.assertEqual(self.first("get contents of url"), A + "downloadurl")

    def test_finds_an_action_by_its_identifier(self):
        self.assertEqual(self.first("is.workflow.actions.text.split"), A + "text.split")
        self.assertEqual(self.first("text.split"), A + "text.split")

    def test_finds_an_action_by_part_of_its_name(self):
        self.assertIn(A + "setclipboard", apple_actions.search("clipboard"))
        self.assertIn(A + "getclipboard", apple_actions.search("clipboard"))

    def test_older_actions_stay_out_of_the_way(self):
        self.assertNotIn(A + "runscene", apple_actions.search("scene"))

    def test_unknown_words_find_nothing(self):
        self.assertEqual(apple_actions.search("zzqqxx"), [])


class Command(unittest.TestCase):
    def test_shows_the_identifier_and_what_each_field_takes(self):
        code, out = find_action("split", "text")
        self.assertEqual(code, 0, out)
        self.assertIn("Split Text", out)
        self.assertIn("is.workflow.actions.text.split", out)
        self.assertRegex(out, r"text\s+\(required\).*\{name\}")
        self.assertRegex(out, r"WFTextSeparator.*New Lines.*Spaces")

    def test_says_when_an_action_is_on_the_mac_only(self):
        self.assertIn("Mac only", find_action("runapplescript")[1])

    def test_says_when_an_action_needs_ios_27(self):
        self.assertIn("iOS 27", find_action("additemtolist")[1])

    def test_unknown_words_exit_1_with_a_next_step(self):
        code, out = find_action("zzqqxx")
        self.assertEqual(code, 1)
        self.assertIn("--all", out)

    def test_all_lists_every_action(self):
        code, out = find_action("--all")
        self.assertEqual(code, 0)
        self.assertGreater(len(out.splitlines()), 300)


if __name__ == "__main__":
    unittest.main()
