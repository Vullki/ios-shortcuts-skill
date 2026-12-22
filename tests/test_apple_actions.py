#!/usr/bin/env python3
"""Tests for apple_actions.py and find_action.py: Apple's action list and how an agent looks things up in it."""
from __future__ import annotations

import os
import subprocess
import sys
import unittest

from paths import SCRIPTS
import apple_actions

A = "is.workflow.actions."

# What people say, and the action that has to come first when an agent looks it up.
EVERYDAY = {
    A + "dnd.set": ("do not disturb", "dnd", "focus mode"),
    A + "appearance": ("dark mode",),
    A + "flashlight": ("turn on the flashlight", "torch"),
    "com.apple.mobilephone.call": ("call my mom", "phone someone"),
    "com.apple.facetime.facetime": ("facetime", "video call"),
    "com.apple.mobiletimer-framework.MobileTimerIntents.MTCreateAlarmIntent": ("set an alarm", "wake me up"),
    "com.apple.mobilenotes.SharingExtension": ("make a note", "create note"),
    "com.apple.ShortcutsActions.SetSilentModeAction": ("silent mode", "mute"),
    A + "date": ("what day is it", "current date"),
    A + "text.changecase": ("capital letters",),
    A + "text.trimwhitespace": ("remove extra spaces",),
    "com.apple.clock.StartStopwatchIntent": ("stopwatch",),
    "com.apple.reminders.TTRCreateListAppIntent": ("new reminders list",),
    A + "getitemfromlist": ("last item",),
    A + "sendmessage": ("send a whatsapp message", "text my wife", "sms", "imessage"),
    A + "getdirections": ("directions home", "navigate"),
    A + "playmusic": ("play music", "play a song"),
    A + "pausemusic": ("pause music",),
    A + "skipforward": ("next song",),
    A + "getcurrentsong": ("song name",),
    A + "addtoplaylist": ("add song to playlist",),
    A + "timer.start": ("start a timer", "countdown"),
    A + "text.combine": ("join text",),
    A + "text.split": ("split text",),
    A + "text.translate": ("translate",),
    A + "generatebarcode": ("qr code", "make qr code"),
    A + "scanbarcode": ("scan qr code",),
    A + "number.random": ("random number",),
    A + "addnewevent": ("add to calendar", "new appointment"),
    A + "addnewreminder": ("remind me", "add a todo"),
    A + "getbatterylevel": ("battery level",),
    A + "weather.currentconditions": ("weather",),
    A + "weather.forecast": ("weather tomorrow", "will it rain"),
    A + "setvolume": ("volume",),
    A + "setbrightness": ("brightness",),
    A + "wallpaper.set": ("change wallpaper",),
    A + "takescreenshot": ("take a screenshot",),
    A + "wifi.set": ("wifi off", "turn off wi-fi"),
    A + "bluetooth.set": ("bluetooth",),
    A + "cellulardata.set": ("mobile data",),
    A + "personalhotspot.set": ("hotspot",),
    A + "airplanemode.set": ("airplane mode",),
    A + "lowpowermode.set": ("low power mode",),
    A + "vibrate": ("vibrate",),
    A + "speaktext": ("read aloud", "speak"),
    A + "dictatetext": ("dictate",),
    A + "openapp": ("open an app", "launch app"),
    A + "sendemail": ("send an email",),
    A + "takephoto": ("take a photo", "take a picture"),
    A + "getlastphoto": ("latest photo",),
    A + "filter.photos": ("find photos",),
    A + "deletephotos": ("delete photos",),
    A + "savetocameraroll": ("save photo",),
    A + "getcurrentlocation": ("current location", "gps"),
    A + "searchlocalbusinesses": ("restaurant nearby",),
    A + "gettraveltime": ("travel time",),
    A + "recordaudio": ("record audio", "record my voice"),
    A + "airdropdocument": ("airdrop",),
    A + "makepdf": ("make pdf",),
    A + "makezip": ("zip files",),
    A + "unzip": ("unzip",),
    A + "file.rename": ("rename file",),
    A + "documentpicker.save": ("save file",),
    A + "share": ("share",),
    A + "lockscreen": ("lock screen",),
    A + "returntohomescreen": ("go to home screen",),
    A + "filter.health.quantity": ("steps",),
    A + "health.quantity.log": ("log water",),
    A + "ask": ("ask for input", "ask a question"),
    A + "notification": ("show notification",),
    A + "alert": ("popup",),
    A + "delay": ("wait", "sleep 5 seconds"),
    A + "exit": ("stop shortcut",),
    A + "runworkflow": ("run another shortcut",),
    A + "downloadurl": ("api request", "http post", "fetch url"),
    A + "detect.dictionary": ("parse json",),
    A + "setclipboard": ("copy to clipboard",),
    A + "getclipboard": ("paste",),
    A + "count": ("word count",),
    A + "choosefromlist": ("choose from a list",),
    A + "choosefrommenu": ("menu",),
    A + "date": ("current date", "today"),
    A + "format.date": ("format date",),
    A + "measurement.convert": ("convert units",),
    A + "calculateexpression": ("convert currency",),
    A + "extracttextfromimage": ("ocr", "text from image"),
    A + "image.resize": ("resize a picture",),
    A + "image.convert": ("compress photo",),
    A + "image.crop": ("crop",),
    A + "image.rotate": ("rotate image",),
    A + "image.removebackground": ("remove background",),
    A + "askllm": ("chatgpt", "ai"),
    "com.apple.WritingTools.WritingToolsAppIntentsExtension.SummarizeTextIntent": ("summarize",),
    A + "shazamMedia": ("shazam",),
    A + "repeat.count": ("loop",),
    A + "repeat.each": ("for each",),
    A + "conditional": ("if",),
    A + "properties.contacts": ("get phone number of contact",),
    A + "filter.contacts": ("find contact",),
    A + "homeaccessory": ("home lights", "scene"),
    A + "statistics": ("add up numbers", "average"),
    A + "round": ("round",),
    A + "math": ("calculate", "percentage"),
}


def find_action(*words):
    done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "find_action.py"), *words],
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

    def test_every_hint_belongs_to_a_field(self):
        hinted = [(ident, key) for ident, action in apple_actions.ACTIONS.items() for key in action.get("hints", {})]
        self.assertTrue(hinted)
        for ident, key in hinted:
            self.assertIn(key, apple_actions.ACTIONS[ident]["fields"], ident)

    def test_actions_of_apple_apps_name_the_app_and_its_intent(self):
        named = {ident: action["intent"] for ident, action in apple_actions.ACTIONS.items() if "intent" in action}
        self.assertIn("com.apple.mobilenotes.SharingExtension", named)
        for ident, intent in named.items():
            self.assertEqual(len(intent), 3, ident)
            self.assertTrue(intent[0].startswith("com.apple.") and all(intent), ident)

    def test_required_fields_are_real_fields(self):
        for ident, action in apple_actions.ACTIONS.items():
            self.assertFalse(set(action.get("needs", [])) & set(action.get("wants", [])), ident)
            for key in action.get("needs", []) + action.get("wants", []):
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

    def test_finds_an_action_by_what_people_call_it(self):
        found = {words: self.first(words) for action in EVERYDAY for words in EVERYDAY[action]}
        self.assertEqual(found, {words: action for action in EVERYDAY for words in EVERYDAY[action]})

    def test_small_words_and_plurals_make_no_difference(self):
        self.assertEqual(apple_actions.search("crop the images"), apple_actions.search("crop image"))
        self.assertEqual(self.first("the"), self.first("the"))  # small words alone still look something up

    def test_the_iphone_comes_before_the_mac_and_other_apps(self):
        self.assertEqual(self.first("create note"), "com.apple.mobilenotes.SharingExtension")
        self.assertEqual(self.first("evernote"), A + "evernote.append")
        self.assertEqual(self.first("run applescript"), A + "runapplescript")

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

    def test_says_when_an_action_needs_another_app(self):
        self.assertIn("needs Trello", find_action("trello.get")[1])
        self.assertEqual(self.first_line("add todoist item").count("todoist"), 0)  # Apple no longer offers this one

    def first_line(self, words):
        return find_action(*words.split())[1].splitlines()[0].lower()

    def test_says_how_to_fill_a_field_that_the_app_fills_from_a_picker(self):
        self.assertRegex(find_action("addnewreminder")[1], r"WFCalendarDescriptor.*name of the list")
        self.assertRegex(find_action("get.playlist")[1], r"WFPlaylistName.*name of the playlist")
        self.assertRegex(find_action("dnd.set")[1], r"FocusModes.*leave it out.*Do Not Disturb")

    def test_shows_the_fields_of_append_to_note_that_shortcuts_really_use(self):
        out = find_action("appendnote")[1].split("\n\n")[0]
        self.assertRegex(out, r"WFNote.*\{name\}")
        self.assertRegex(out, r"WFInput.*text")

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
