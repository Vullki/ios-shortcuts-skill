#!/usr/bin/env python3
"""Tests for validate_shortcut.py and fix_shortcut.py.

    python tests/test_lint.py

Two promises: every mistake the linter claims to catch is caught, and shapes that
real iPhone exports contain are left alone.
"""
from __future__ import annotations

import copy
import os
import plistlib
import unittest

from paths import ROOT
import fix_shortcut
import make_fixture
from build_shortcut import build
from shortcut_lib import set_uuid_seed
from validate_shortcut import validate

A = "is.workflow.actions."
PH = "\ufffc"
U1 = "7F3A4E91-C2D8-4B56-BE5A-0242AC120002"
U2 = "3B1C2D4E-5F60-4718-8293-A4B5C6D7E8F9"
U3 = "9E8D7C6B-5A49-4382-9170-6F5E4D3C2B1A"
U4 = "1A2B3C4D-5E6F-4708-8192-A3B4C5D6E7F8"
ICON = {"WFWorkflowIconGlyphNumber": 59511, "WFWorkflowIconStartColor": 4278190080}


def act(name, **params):
    return {"WFWorkflowActionIdentifier": name if "." in name and name.startswith(("is.", "com.")) else A + name,
            "WFWorkflowActionParameters": params}


def wf(*actions, **root):
    plist = {"WFWorkflowActions": list(actions), "WFWorkflowClientVersion": "5037.0.17", "WFWorkflowIcon": ICON,
             "WFWorkflowInputContentItemClasses": ["WFStringContentItem"]}
    plist.update(root)
    return plist


def ref(uuid=U1, name="Text"):
    return {"Type": "ActionOutput", "OutputUUID": uuid, "OutputName": name}


def var(name):
    return {"Type": "Variable", "VariableName": name}


def att(reference=None):
    return {"Value": reference or ref(), "WFSerializationType": "WFTextTokenAttachment"}


def tok(text, ranges=None):
    value = {"string": text}
    if ranges is not None:
        value["attachmentsByRange"] = ranges
    return {"Value": value, "WFSerializationType": "WFTextTokenString"}


def dictionary(*items):
    return {"Value": {"WFDictionaryFieldValueItems": list(items)}, "WFSerializationType": "WFDictionaryFieldValue"}


def subject(reference=None):
    return {"Type": "Variable", "Variable": att(reference)}


TEXT = act("gettext", UUID=U1, WFTextActionText="hello")
SHOW = act("showresult", Text="done")


def when(condition, reference=None, group="G1", **more):
    """An If with an empty body, ready to follow the Text action."""
    opener = act("conditional", GroupingIdentifier=group, WFControlFlowMode=0, WFCondition=condition,
                 WFInput=subject(reference), **more)
    return opener, act("conditional", GroupingIdentifier=group, WFControlFlowMode=2)


class LintCase(unittest.TestCase):
    def codes(self, plist, severity, **options):
        return validate(plist, **options).codes(severity)

    def assertCaught(self, code, *actions, severity="error", **options):
        found = validate(wf(*actions), **options)
        self.assertIn(code, found.codes(severity), found.items)
        return next(f["message"] for f in found.items if f["code"] == code)

    def assertFine(self, *actions, code=None, **options):
        """No errors and no warnings; with `code`, only that code must stay quiet."""
        found = validate(wf(*actions), **options)
        loud = [f for f in found.items if f["severity"] != "info"]
        if code:
            loud = [f for f in loud if f["code"] == code]
        self.assertEqual(loud, [])


class RealExports(LintCase):
    """Shapes found in shortcuts exported from iPhones. None of them may be refused."""

    def test_a_plain_working_shortcut(self):
        self.assertFine(
            act("getclipboard", UUID=U1, CustomOutputName="Clipboard"),
            act("gettext", UUID=U2, WFTextActionText=tok("Clipboard: " + PH, {"{11, 1}": ref(U1, "Clipboard")})),
            act("showresult", Text=tok(PH, {"{0, 1}": ref(U2)})))

    def test_text_without_a_variable_list(self):
        self.assertFine(act("showresult", Text=tok("hello")))

    def test_lower_case_uuids(self):
        self.assertFine(act("gettext", UUID=U1.lower(), WFTextActionText="hello"),
                        act("showresult", Text=tok(PH, {"{0, 1}": ref(U1.lower())})))

    def test_an_icon_with_its_own_image(self):
        plist = wf(SHOW, WFWorkflowIcon=dict(ICON, WFWorkflowIconImageData=b""))
        self.assertEqual(self.codes(plist, "error") + self.codes(plist, "warning"), [])

    def test_variables_listed_in_any_order(self):
        self.assertFine(TEXT, act("getclipboard", UUID=U2),
                        act("showresult", Text=tok("a " + PH + " b " + PH, {"{6, 1}": ref(U2), "{2, 1}": ref(U1)})))

    def test_links_and_texts_that_take_a_variable_on_its_own(self):
        self.assertFine(TEXT, act("text.split", UUID=U2, text=att(), WFTextSeparator="New Lines"),
                        act("openurl", WFInput=att(ref(U2, "Split Text"))))
        self.assertFine(act("openurl", WFInput="https://vullki.com"))

    def test_a_calculation_with_variables(self):
        self.assertFine(TEXT, act("math", UUID=U2, WFInput=att(), WFMathOperation="×", WFMathOperand=att()), SHOW)

    def test_fields_the_app_adds_for_its_own_screen(self):
        self.assertFine(TEXT, act("downloadurl", UUID=U2, WFURL="https://example.com", WFHTTPMethod="GET",
                                  ShowHeaders=True, Advanced=True),
                        act("openurl", **{"WFInput": att(), "Show-WFInput": True}))

    def test_every_kind_of_comparison(self):
        for condition, literal in ((0, {"WFNumberValue": "5"}), (3, {"WFNumberValue": 5}), (2, {"WFDate": att()}),
                                   (4, {"WFConditionalActionString": "yes"}), (4, {"WFNumberValue": "3"}),
                                   (4, {"WFEnumeration": "Wi-Fi"}), (5, {"WFDate": att()}),
                                   (99, {"WFConditionalActionString": tok("a" + PH, {"{1, 1}": ref()})}),
                                   (100, {}), (101, {"WFConditionalActionString": "left over"}), (1002, {}),
                                   (1003, {"WFDate": att(), "WFAnotherDate": att()}),
                                   (1003, {"WFNumberValue": "1", "WFAnotherNumber": "9"})):
            with self.subTest(condition=condition, literal=list(literal)):
                self.assertFine(TEXT, *when(condition, **literal), SHOW)

    def test_an_if_with_several_conditions(self):
        several = {"WFSerializationType": "WFContentPredicateTableTemplate", "Value": {"WFActionParameterFilterTemplates": []}}
        self.assertFine(act("conditional", GroupingIdentifier="G1", WFControlFlowMode=0, WFConditions=several),
                        act("conditional", GroupingIdentifier="G1", WFControlFlowMode=2), SHOW)

    def test_a_file_from_an_old_app_version(self):
        """Before iOS 13 an action took the previous result by itself, and conditions were names."""
        old = wf(act("getclipboard"), act("setvariable", WFVariableName="Clip"),
                 act("conditional", GroupingIdentifier="G1", WFControlFlowMode=0, WFCondition="Equals",
                     WFConditionalActionString="yes"),
                 act("conditional", GroupingIdentifier="G1", WFControlFlowMode=2), act("openurl"),
                 WFWorkflowClientVersion="754")
        self.assertEqual(self.codes(old, "error"), [])

    def test_an_action_that_belongs_to_an_app(self):
        found = validate(wf(act("com.openai.chat.AskIntent", prompt="hi")))
        self.assertEqual(found.codes("error") + found.codes("warning"), [])
        self.assertIn("I_APP_ACTION", found.codes("info"))

    def test_running_another_shortcut_by_name(self):
        self.assertFine(act("runworkflow", UUID=U1, WFWorkflow={"workflowName": "Log", "isSelf": False}))
        self.assertFine(act("runworkflow", UUID=U1, WFWorkflowName="Log"))

    def test_loop_variables(self):
        self.assertFine(TEXT, act("repeat.each", GroupingIdentifier="G1", WFControlFlowMode=0, WFInput=att()),
                        act("repeat.count", GroupingIdentifier="G2", WFControlFlowMode=0, WFRepeatCount=2),
                        act("showresult", Text=tok(PH + PH, {"{0, 1}": var("Repeat Item"), "{1, 1}": var("Repeat Index 2")})),
                        act("repeat.count", GroupingIdentifier="G2", WFControlFlowMode=2),
                        act("repeat.each", GroupingIdentifier="G1", WFControlFlowMode=2))

    def test_the_name_an_output_is_shown_under_is_only_a_label(self):
        found = validate(wf(act("getclipboard", UUID=U1, CustomOutputName="link"),
                            act("showresult", Text=tok(PH, {"{0, 1}": ref(U1, "Clipboard")}))))
        self.assertEqual(found.codes("error"), [])
        self.assertIn("W_OUTPUT_NAME", found.codes("warning"))

    def test_a_missing_name(self):
        """The iPhone takes the name from the file, and signing drops the one inside."""
        self.assertFine(SHOW)


class Actions(LintCase):
    def test_an_invented_action_is_an_error_that_names_the_real_one(self):
        message = self.assertCaught("E_UNKNOWN_ACTION", TEXT, act("quicklook", WFInput=att()))
        self.assertIn("is.workflow.actions.previewdocument", message)

    def test_a_mac_action(self):
        shell = act("runshellscript", UUID=U1, Script="echo hi")
        self.assertCaught("E_MACOS_ONLY", shell)
        self.assertFine(shell, code="E_MACOS_ONLY", target="macos")

    def test_a_mac_action_behind_a_device_check_is_only_a_warning(self):
        found = validate(wf(act("getdevicedetails", UUID=U2, WFDeviceDetail="Device Model"),
                            act("runshellscript", UUID=U1, Script="echo hi")))
        self.assertNotIn("E_MACOS_ONLY", found.codes("error"))
        self.assertIn("W_MACOS_ONLY", found.codes("warning"))

    def test_an_ios_27_action(self):
        store = act("setstoredcontent", UUID=U2, WFInput=tok(PH, {"{0, 1}": ref()}), WFStoredContentKey="last")
        self.assertCaught("W_NEWER_ACTION", TEXT, store, severity="warning")
        self.assertCaught("E_NEWER_ACTION", TEXT, store, min_os=26)
        self.assertFine(TEXT, store, min_os=27)

    def test_actions_that_most_devices_have_by_now(self):
        silent = act("com.apple.ShortcutsActions.SetSilentModeAction", operation="turn", state=True)
        self.assertFine(silent, code="W_NEWER_ACTION")
        self.assertFine(silent, code="E_NEWER_ACTION", min_os=17)
        self.assertCaught("E_NEWER_ACTION", silent, min_os=16)

    def test_a_unit_as_plain_text(self):
        self.assertCaught("E_FIELD_SHAPE", TEXT, act("measurement.convert", WFInput=att(), WFMeasurementUnit="km"))
        self.assertFine(TEXT, act("measurement.convert", WFInput=att(), WFMeasurementUnit={"WFNSUnitSymbol": "km", "WFNSUnitType": "Length"}),
                        code="E_FIELD_SHAPE")

    def test_a_picker_field_with_a_variable_inside_a_text(self):
        reminder = act("addnewreminder", WFCalendarItemTitle="Milk", WFCalendarDescriptor=tok("My " + PH, {"{3, 1}": ref()}))
        self.assertCaught("E_FIELD_SHAPE", TEXT, reminder)

    def test_an_apple_intelligence_action(self):
        self.assertCaught("W_AI_DEVICE", act("askllm", UUID=U1, WFLLMPrompt="hi"), SHOW, severity="warning")

    def test_broken_actions(self):
        self.assertIn("E_BAD_ACTION", self.codes(wf("nonsense"), "error"))
        self.assertIn("E_NO_IDENTIFIER", self.codes(wf({"WFWorkflowActionParameters": {}}), "error"))
        self.assertIn("E_BAD_PARAMS", self.codes(wf({"WFWorkflowActionIdentifier": A + "exit",
                                                      "WFWorkflowActionParameters": []}), "error"))

    def test_files_that_are_not_shortcuts(self):
        self.assertEqual(self.codes([], "error"), ["E_ROOT"])
        self.assertEqual(self.codes({}, "error"), ["E_NO_ACTIONS"])
        self.assertIn("W_EMPTY", self.codes(wf(), "warning"))


class Fields(LintCase):
    def test_a_field_name_from_another_action(self):
        message = self.assertCaught("E_INPUT_KEY", act("openurl", WFURL="https://vullki.com"))
        self.assertIn("WFInput", message)
        self.assertIn("WFURL", message)

    def test_a_missing_input(self):
        self.assertIn("WFInput", self.assertCaught("E_MISSING_FIELD", act("getvalueforkey", UUID=U1, WFDictionaryKey="a"), SHOW))

    def test_a_variable_set_without_an_input(self):
        """People use this to empty a variable, so it is no error."""
        self.assertCaught("W_NO_INPUT", act("setvariable", WFVariableName="Total"), SHOW, severity="warning")
        self.assertFine(act("setvariable", WFVariableName="Total"), SHOW, code="E_MISSING_FIELD")

    def test_a_field_that_people_always_fill(self):
        for name, key in (("playmusic", "WFMediaItems"), ("image.convert", "WFInput"), ("properties.images", "WFContentItemPropertyName"),
                          ("alert", "WFAlertActionMessage")):
            self.assertIn(key, self.assertCaught("W_MISSING_FIELD", act(name), severity="warning"))
        self.assertFine(act("alert", WFAlertActionMessage="Hi"))
        self.assertIn("WFInput", self.assertCaught("E_INPUT_KEY", TEXT, act("image.convert", WFImage=att())))

    def test_the_end_of_a_block_needs_no_input(self):
        self.assertFine(TEXT, act("repeat.each", GroupingIdentifier="G1", WFControlFlowMode=0, WFInput=att()), SHOW,
                        act("repeat.each", GroupingIdentifier="G1", WFControlFlowMode=2))

    def test_an_unknown_field_beside_a_good_input(self):
        self.assertIn("WFSound", self.assertCaught(
            "W_UNKNOWN_FIELD", act("notification", WFNotificationActionBody="x", WFSound=True), severity="warning"))

    def test_text_where_a_variable_belongs(self):
        for text in ("hello", tok("hello " + PH, {"{6, 1}": ref()})):
            message = self.assertCaught("E_FIELD_SHAPE", TEXT, act("setvariable", WFVariableName="Greeting", WFInput=text), SHOW)
            self.assertIn("Text action", message)

    def test_a_bare_variable_where_text_belongs(self):
        self.assertCaught("E_FIELD_SHAPE", TEXT, act("detect.link", UUID=U2, WFInput=att()), SHOW)

    def test_a_number_in_quotes(self):
        self.assertCaught("E_FIELD_SHAPE", act("delay", WFDelayTime="3"), SHOW)
        self.assertCaught("W_FIELD_SHAPE", act("setvolume", WFVolume="0.5"), severity="warning")
        self.assertFine(act("delay", WFDelayTime=3), SHOW)

    def test_words_around_a_variable_in_a_number_field(self):
        self.assertCaught("E_FIELD_SHAPE", TEXT, act("number", UUID=U2, WFNumberActionNumber=tok("about " + PH, {"{6, 1}": ref()})), SHOW)

    def test_a_switch_written_as_text(self):
        self.assertCaught("E_FIELD_SHAPE", act("notification", WFNotificationActionBody="x", WFNotificationActionSound="true"))

    def test_a_plain_json_object_where_a_dictionary_belongs(self):
        self.assertCaught("E_FIELD_SHAPE", act("downloadurl", UUID=U1, WFURL="https://example.com",
                                               WFHTTPHeaders={"Accept": "text/plain"}), SHOW)
        self.assertFine(act("downloadurl", UUID=U1, WFURL="https://example.com", WFHTTPHeaders=dictionary()), SHOW)

    def test_a_phone_number_written_as_text(self):
        self.assertCaught("E_FIELD_SHAPE", act("sendmessage", UUID=U1, WFSendMessageActionRecipients="+15555550100",
                                               WFSendMessageContent="hi"))

    def test_a_choice_the_app_does_not_offer(self):
        message = self.assertCaught("W_UNKNOWN_CHOICE", TEXT, act("text.changecase", UUID=U2, text=att(), WFCaseType="uppercase"),
                                    SHOW, severity="warning")
        self.assertIn("UPPERCASE", message)

    def test_ascii_math_signs(self):
        for sign in "*/":
            self.assertCaught("E_MATH_OP", TEXT, act("math", UUID=U2, WFInput=att(), WFMathOperation=sign, WFMathOperand="2"), SHOW)

    def test_a_blank_location(self):
        self.assertCaught("E_EMPTY_LOCATION", act("weather.currentconditions", UUID=U1, WFWeatherCustomLocation=" "), SHOW)

    def test_an_empty_required_text(self):
        self.assertCaught("W_EMPTY_FIELD", act("showresult", Text=""), severity="warning")

    def test_a_placeholder_left_as_text(self):
        self.assertIn("{name}", self.assertCaught("W_LITERAL_PLACEHOLDER", act("showresult", Text="Hello {name}"), severity="warning"))

    def test_braces_in_patterns_and_scripts_are_fine(self):
        self.assertFine(TEXT, act("text.replace", UUID=U2, WFInput=tok(PH, {"{0, 1}": ref()}), WFReplaceTextFind=r"\p{L}"), SHOW)
        self.assertFine(act("runjavascriptonwebpage", UUID=U1, WFInput=att(var("Shortcut Input")), WFJavaScript="const {title} = document"),
                        SHOW, code="W_LITERAL_PLACEHOLDER")


class Texts(LintCase):
    def test_a_variable_one_character_off(self):
        self.assertCaught("E_TOKEN_RANGE", TEXT, act("showresult", Text=tok("Hello " + PH, {"{7, 1}": ref()})))

    def test_emoji_count_as_two(self):
        self.assertFine(TEXT, act("showresult", Text=tok("🎉 " + PH, {"{3, 1}": ref()})))
        self.assertCaught("E_TOKEN_RANGE", TEXT, act("showresult", Text=tok("🎉 " + PH, {"{2, 1}": ref()})))

    def test_a_gap_with_no_variable(self):
        self.assertCaught("E_TOKEN_RANGE", act("showresult", Text=tok("Hello " + PH)))

    def test_a_variable_wrapped_twice(self):
        self.assertCaught("E_TOKEN_NESTED", TEXT, act("showresult", Text=tok(PH, {"{0, 1}": att()})))


class Conditions(LintCase):
    def test_an_if_without_an_input(self):
        opener, closer = when(100)
        del opener["WFWorkflowActionParameters"]["WFInput"]
        self.assertCaught("E_COND_NO_INPUT", opener, closer, SHOW)

    def test_an_input_without_its_wrapper(self):
        opener, closer = when(100)
        opener["WFWorkflowActionParameters"]["WFInput"] = att()
        self.assertCaught("E_COND_INPUT", TEXT, opener, closer, SHOW)

    def test_a_condition_written_as_a_name(self):
        self.assertIn("99", self.assertCaught("E_COND_CODE", TEXT, *when("Contains", WFConditionalActionString="x"), SHOW))

    def test_no_condition_at_all(self):
        opener, closer = when(100)
        del opener["WFWorkflowActionParameters"]["WFCondition"]
        self.assertCaught("E_COND_CODE", TEXT, opener, closer, SHOW)

    def test_nothing_to_compare_with(self):
        self.assertCaught("E_COND_LITERAL", TEXT, *when(2), SHOW)
        self.assertCaught("E_COND_LITERAL", TEXT, *when(99), SHOW)
        self.assertCaught("E_COND_LITERAL", TEXT, *when(1003, WFNumberValue="1"), SHOW)
        self.assertCaught("W_COND_NO_VALUE", TEXT, *when(4), SHOW, severity="warning")

    def test_an_unknown_code(self):
        self.assertCaught("W_UNKNOWN_CONDITION", TEXT, *when(7), SHOW, severity="warning")


class Blocks(LintCase):
    def cond(self, group, mode):
        return act("conditional", GroupingIdentifier=group, WFControlFlowMode=mode,
                   **({"WFCondition": 100, "WFInput": subject({"Type": "ExtensionInput"})} if mode == 0 else {}))

    def test_blocks_that_cross(self):
        self.assertCaught("E_GROUP_NESTING", self.cond("g1", 0), self.cond("g2", 0), self.cond("g1", 2), self.cond("g2", 2))

    def test_blocks_inside_each_other(self):
        self.assertFine(self.cond("g1", 0), self.cond("g2", 0), self.cond("g2", 2), self.cond("g1", 1), self.cond("g1", 2))

    def test_blocks_left_open_or_never_opened(self):
        self.assertCaught("E_UNCLOSED_GROUP", self.cond("g1", 0))
        self.assertCaught("E_ORPHAN_BRANCH", self.cond("g1", 1))
        self.assertCaught("E_ORPHAN_END", self.cond("g1", 2))

    def test_a_block_without_a_group(self):
        self.assertCaught("E_GROUPING_ID", act("conditional", WFControlFlowMode=2))

    def test_an_end_of_another_kind(self):
        self.assertCaught("E_GROUP_ID_MISMATCH", self.cond("g1", 0), act("repeat.each", GroupingIdentifier="g1", WFControlFlowMode=2))

    def test_a_mode_that_is_not_a_number(self):
        self.assertCaught("E_MODE_TYPE", act("conditional", GroupingIdentifier="g1", WFControlFlowMode="0"))

    def menu(self, items, cases):
        yield act("choosefrommenu", GroupingIdentifier="m", WFControlFlowMode=0, WFMenuPrompt="Pick", WFMenuItems=items)
        for title in cases:
            yield act("choosefrommenu", GroupingIdentifier="m", WFControlFlowMode=1, WFMenuItemTitle=title)
        yield act("choosefrommenu", GroupingIdentifier="m", WFControlFlowMode=2)

    def test_menu_items_and_cases_that_match(self):
        self.assertFine(*self.menu(["Call", "Text"], ["Call", "Text"]))

    def test_a_menu_item_without_a_case(self):
        self.assertIn("Text", self.assertCaught("E_MENU_ITEM_NO_CASE", *self.menu(["Call", "Text"], ["Call", "text"])))

    def test_a_case_the_menu_never_shows(self):
        self.assertCaught("W_MENU_CASE_UNUSED", *self.menu(["Call"], ["Call", "Email"]), severity="warning")

    def test_menu_items_that_hold_variables_are_left_alone(self):
        item = {"WFItemType": 0, "WFValue": tok(PH, {"{0, 1}": ref()})}
        self.assertFine(TEXT, *self.menu(["Call", item], ["Call", "Anything"]))


class References(LintCase):
    def test_a_reference_to_nothing(self):
        self.assertCaught("E_DANGLING_REF", act("setclipboard", WFInput=att(ref(U4))))

    def test_a_result_used_before_it_exists(self):
        copy_it = act("setclipboard", UUID=U2, WFInput=att())
        self.assertCaught("W_FORWARD_REF", copy_it, TEXT, severity="warning")
        self.assertFine(TEXT, copy_it)

    def test_two_actions_with_one_uuid(self):
        """The app itself writes this at times and the shortcut still runs, so it is no error."""
        self.assertCaught("W_DUPLICATE_UUID", TEXT, TEXT, act("setclipboard", WFInput=att()), severity="warning")

    def test_a_uuid_that_is_not_one(self):
        self.assertCaught("E_BAD_UUID", act("gettext", UUID="step-1", WFTextActionText="x"), SHOW)
        self.assertCaught("W_PLACEHOLDER_UUID", act("gettext", UUID="AAAAAAAA-AAAA-AAAA-AAAA-AAAAAAAAAAAA", WFTextActionText="x"),
                          SHOW, severity="warning")

    def test_a_variable_nobody_sets(self):
        self.assertIn("Total", self.assertCaught("W_UNSET_VARIABLE", act("setclipboard", WFInput=att(var("Total"))), severity="warning"))
        self.assertFine(TEXT, act("setvariable", WFVariableName="Total", WFInput=att()), act("setclipboard", WFInput=att(var("Total"))))

    def test_a_loop_variable_outside_its_loop(self):
        self.assertCaught("W_LOOP_VARIABLE", act("setclipboard", WFInput=att(var("Repeat Item"))), severity="warning")
        self.assertCaught("W_LOOP_VARIABLE", TEXT, act("repeat.each", GroupingIdentifier="G1", WFControlFlowMode=0, WFInput=att()),
                          act("setclipboard", WFInput=att(var("Repeat Item 2"))),
                          act("repeat.each", GroupingIdentifier="G1", WFControlFlowMode=2), severity="warning")

    def test_a_named_result_nobody_uses(self):
        self.assertIn("I_UNUSED_OUTPUT", self.codes(wf(act("getclipboard", UUID=U1, CustomOutputName="clip"), SHOW), "info"))
        self.assertNotIn("I_UNUSED_OUTPUT", self.codes(wf(act("getclipboard", UUID=U1), SHOW), "info"))


class Root(LintCase):
    def test_icon(self):
        self.assertIn("W_NO_ICON", self.codes(wf(SHOW, WFWorkflowIcon=None), "warning"))
        self.assertIn("W_ICON_COLOR", self.codes(wf(SHOW, WFWorkflowIcon={"WFWorkflowIconGlyphNumber": 59511}), "warning"))
        self.assertIn("W_ICON_KEYS", self.codes(wf(SHOW, WFWorkflowIcon=dict(ICON, glyph=1)), "warning"))

    def test_ending_on_an_action_that_shows_nothing(self):
        self.assertCaught("W_NO_VISIBLE_OUTPUT", act("getclipboard", UUID=U1), severity="warning")
        for last in (SHOW, act("openurl", WFInput="https://vullki.com"), act("previewdocument", WFInput=att()), act("exit")):
            self.assertFine(TEXT, last, code="W_NO_VISIBLE_OUTPUT")

    def test_shortcut_input_outside_the_share_sheet(self):
        use = act("showresult", Text=tok(PH, {"{0, 1}": {"Type": "ExtensionInput"}}))
        self.assertIn("I_NOT_IN_SHARE_SHEET", self.codes(wf(use), "info"))
        self.assertNotIn("I_NOT_IN_SHARE_SHEET", self.codes(wf(use, WFWorkflowTypes=["ActionExtension"]), "info"))

    def test_import_questions_have_to_point_at_their_action(self):
        def said(index, key="WFTextActionText"):
            question = {"ActionIndex": index, "Category": "Parameter", "ParameterKey": key, "Text": "Whose number?", "DefaultValue": ""}
            plist = wf(act("comment", WFCommentActionText="Hi"), TEXT, act("com.example.App.DoIt", thing="x"), SHOW, WFWorkflowImportQuestions=[question])
            return [f["message"] for f in validate(plist).items if f["code"] == "W_IMPORT_QUESTION"]
        self.assertEqual(said(1), [])
        self.assertEqual(said(2), [], "the fields of other apps are unknown")
        folder = wf(act("folder", UUID=U1), SHOW, WFWorkflowImportQuestions=[{"ActionIndex": 0, "ParameterKey": "WFFolder", "Text": "Which folder?"}])
        self.assertNotIn("W_IMPORT_QUESTION", validate(folder).codes())
        self.assertIn('"Whose number?" fills WFTextActionText of action 0 (Comment), which has no such field. Set its ActionIndex to 1.', said(0)[0])
        self.assertIn("there is no action 9", said(9)[0])
        self.assertIn("which has no such field.", said(0, "Nonsense")[0])



class Fixer(LintCase):
    TEXT_ID = 2

    def two_variables(self, ranges):
        return wf(act("getclipboard", UUID=U1, CustomOutputName="name"), act("getclipboard", UUID=U2, CustomOutputName="age"),
                  act("gettext", UUID=U3, WFTextActionText=tok("Hello " + PH + " age " + PH, ranges)), SHOW)

    def ranges(self, plist):
        return plist["WFWorkflowActions"][self.TEXT_ID]["WFWorkflowActionParameters"]["WFTextActionText"]["Value"]["attachmentsByRange"]

    def test_one_wrong_offset_is_repaired_without_swapping_variables(self):
        fixed = fix_shortcut.fix(self.two_variables({"{14, 1}": ref(U2, "age"), "{6, 1}": ref(U1, "name")}))
        self.assertEqual({k: v["OutputName"] for k, v in self.ranges(fixed).items()}, {"{6, 1}": "name", "{12, 1}": "age"})
        self.assertEqual(self.codes(fixed, "error"), [])

    def test_a_correct_file_is_left_alone(self):
        good = self.two_variables({"{12, 1}": ref(U2, "age"), "{6, 1}": ref(U1, "name")})
        self.assertEqual(fix_shortcut.fix(good), good)

    def test_two_wrong_offsets_are_never_guessed(self):
        bad = self.two_variables({"{99, 1}": ref(U2, "age"), "{98, 1}": ref(U1, "name")})
        self.assertEqual(self.ranges(fix_shortcut.fix(bad)), self.ranges(bad))
        self.assertIn("E_TOKEN_RANGE", self.codes(bad, "error"))

    def test_a_variable_wrapped_twice_is_unwrapped(self):
        fixed = fix_shortcut.fix(wf(TEXT, act("showresult", Text=tok(PH, {"{0, 1}": att()}))))
        self.assertEqual(self.codes(fixed, "error"), [])

    def test_math_signs_and_quoted_numbers(self):
        fixed = fix_shortcut.fix(wf(TEXT, act("math", UUID=U2, WFInput=att(), WFMathOperation="/", WFMathOperand="2"),
                                    act("delay", WFDelayTime="1.5"), SHOW))
        params = [a["WFWorkflowActionParameters"] for a in fixed["WFWorkflowActions"]]
        self.assertEqual((params[1]["WFMathOperation"], params[2]["WFDelayTime"]), ("÷", 1.5))

    def test_the_original_is_never_changed(self):
        bad = self.two_variables({"{14, 1}": ref(U2, "age"), "{6, 1}": ref(U1, "name")})
        before = copy.deepcopy(bad)
        fix_shortcut.fix(bad)
        self.assertEqual(bad, before)


class BrokenDemo(LintCase):
    def test_the_file_is_what_its_spec_builds(self):
        with open(os.path.join(ROOT, "docs", "broken-post-clipboard.shortcut"), "rb") as file:
            self.assertEqual(plistlib.load(file), make_fixture.broken_shortcut())

    def test_it_shows_what_the_checker_catches(self):
        broken = make_fixture.broken_shortcut()
        iphone, mac = (sorted(validate(broken, target=t, min_os=26).codes("error")) for t in ("ios", "macos"))
        self.assertEqual(iphone, sorted(["E_MACOS_ONLY", "E_INPUT_KEY", "E_COND_NO_INPUT", "E_COND_LITERAL",
                                         "E_INPUT_KEY", "E_MATH_OP", "E_MISSING_FIELD", "E_UNCLOSED_GROUP"]))
        self.assertEqual(sorted(mac + ["E_MACOS_ONLY"]), iphone)


if __name__ == "__main__":
    unittest.main()
