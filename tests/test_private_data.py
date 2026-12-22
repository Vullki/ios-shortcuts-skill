#!/usr/bin/env python3
"""Tests for the private-data check that runs before a shortcut leaves the computer.

    python tests/test_private_data.py

All values are made up. Keys are assembled at run time so that secret scanners
do not mistake this file for a leak.
"""
import unittest

import paths  # noqa: F401
from private_data import find_private_data

FAKE_KEY = "sk-" + "a1B2" * 10
VARIABLE = "\ufffc"


def text(value):
    return {"Value": {"string": value, "attachmentsByRange": {}}, "WFSerializationType": "WFTextTokenString"}


def shortcut(*parameters, **top_level):
    actions = [{"WFWorkflowActionIdentifier": "is.workflow.actions.gettext", "WFWorkflowActionParameters": p}
               for p in parameters]
    return dict(top_level, WFWorkflowActions=actions)


def header(name, value):
    return {"WFHTTPHeaders": {"Value": {"WFDictionaryFieldValueItems": [
        {"WFItemType": 0, "WFKey": text(name), "WFValue": text(value)}]},
        "WFSerializationType": "WFDictionaryFieldValue"}}


class Finds(unittest.TestCase):
    def only(self, plist):
        found = find_private_data(plist)
        self.assertEqual(len(found), 1, found)
        return found[0]

    def test_phone_number(self):
        found = self.only(shortcut({"a": "nothing here"}, {"WFTextActionText": "Call +1 (555) 555-0100 today"}))
        self.assertEqual((found.action, found.kind, found.shown), (1, "phone number", "+155…00"))

    def test_phone_number_typed_without_a_plus(self):
        self.assertEqual(self.only(shortcut({"WFTextActionText": "555-555-0100"})).kind, "phone number")

    def test_phone_number_in_a_link(self):
        for link in ("https://wa.me/15555550100?text=Hi", "tel:+15555550100", "whatsapp://send?phone=15555550100"):
            with self.subTest(link=link):
                self.assertEqual(self.only(shortcut({"WFURL": link})).kind, "phone number")

    def test_password_in_a_request_body(self):
        found = self.only(shortcut({"WFTextActionText": '{"user": "jane", "password": "hunter22"}'}))
        self.assertEqual((found.kind, found.shown), ("password or key", "h… (8 characters)"))

    def test_long_plain_number(self):
        found = self.only(shortcut({"WFTextActionText": "Card 4000000000000002"}))
        self.assertEqual((found.kind, found.shown), ("long number", "40…02 (16 digits)"))

    def test_email_address(self):
        found = self.only(shortcut({"WFTextActionText": text("Write to jane.doe@example.com please")}))
        self.assertEqual((found.kind, found.shown), ("email address", "j…@example.com"))

    def test_contact_card_stored_as_bytes(self):
        card = b"BEGIN:VCARD\r\nFN:Jane\r\nTEL:+15555550100\r\nEND:VCARD\r\n"
        self.assertEqual(self.only(shortcut({"WFContactFieldValues": [{"WFContactData": card}]})).kind, "contact card")

    def test_saved_place(self):
        self.assertEqual(self.only(shortcut({"WFLocation": {"Latitude": 1.5, "Longitude": 2.5}})).kind, "saved place")
        self.assertEqual(self.only(shortcut({"WFTextActionText": "26.123456, 50.654321"})).kind, "saved place")

    def test_key_in_a_request_header(self):
        found = self.only(shortcut(header("X-Api-Key", "0f9e8d7c6b5a")))
        self.assertEqual((found.kind, found.shown), ("password or key", "0f9e… (12 characters)"))

    def test_key_after_the_word_bearer(self):
        self.assertEqual(self.only(shortcut(header("Authorization", "Bearer 0f9e8d7c6b5a"))).kind, "password or key")

    def test_key_in_a_web_address(self):
        found = self.only(shortcut({"WFURL": "https://api.example.com/v1?city=Rome&token=0f9e8d7c6b5a"}))
        self.assertEqual((found.kind, found.shown), ("password or key", "0f9e… (12 characters)"))

    def test_password_in_a_web_address(self):
        self.assertEqual(self.only(shortcut({"WFURL": "https://jane:hunter22@example.com/"})).kind, "password or key")

    def test_well_known_key_shapes_anywhere(self):
        self.assertEqual(self.only(shortcut({"WFTextActionText": "use " + FAKE_KEY + " here"})).kind, "password or key")
        hook = "https://hooks.slack.com/services/" + "T0/B0/" + "x" * 20
        self.assertEqual(self.only(shortcut({"WFURL": hook})).kind, "password or key")

    def test_answers_prefilled_in_setup_questions(self):
        found = self.only(shortcut(WFWorkflowImportQuestions=[{"Text": "Your email?", "DefaultValue": "jane@example.com"}]))
        self.assertEqual((found.action, found.kind), (None, "email address"))

    def test_same_value_twice_in_one_action_is_reported_once(self):
        self.only(shortcut({"a": "+15555550100", "b": "+15555550100"}))


class StaysQuiet(unittest.TestCase):
    def test_ordinary_content(self):
        for value in ("Hello!", "2026-12-22 and 22.12.2026", "192.168.100.200", "3.141592653589", "2700.0.4",
                      "https://example.com/a?page=2&city=Rome", "https://example.com/2026/12/22/post-1234567",
                      "Bearer " + VARIABLE, r"^\d{8,}$", "Password: please type it", "Basic information about plants", "meet @ 5 pm", "a@b"):
            with self.subTest(value=value):
                self.assertEqual(find_private_data(shortcut({"WFTextActionText": text(value)})), [])

    def test_header_filled_from_a_variable(self):
        self.assertEqual(find_private_data(shortcut(header("Authorization", "Bearer " + VARIABLE))), [])

    def test_identifiers_made_by_shortcuts(self):
        ids = {"UUID": "12345678-1234-4234-8234-123456789012", "GroupingIdentifier": "12345678-1234-4234-8234-123456789012",
               "WFInput": {"Value": {"OutputUUID": "12345678-1234-4234-8234-123456789012", "Type": "ActionOutput"},
                           "WFSerializationType": "WFTextTokenAttachment"}}
        self.assertEqual(find_private_data(shortcut(ids, WFWorkflowIcon={"WFWorkflowIconStartColor": 4282601983})), [])

    def test_never_shows_a_full_value(self):
        plist = shortcut({"a": "+15555550100"}, {"a": "jane.doe@example.com"}, {"a": FAKE_KEY}, {"a": "4000000000000002"})
        shown = " ".join(found.shown for found in find_private_data(plist))
        for value in ("5555550100", "jane.doe", FAKE_KEY[4:], "00000000000"):
            self.assertNotIn(value, shown)


if __name__ == "__main__":
    unittest.main()
