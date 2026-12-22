#!/usr/bin/env python3
"""Tests that the guides match the scripts. Agents do what the guides say, so a wrong word breaks shortcuts.

    python tests/test_docs.py
"""
from __future__ import annotations

import glob
import json
import os
import re
import shlex
import subprocess
import sys
import unittest
from urllib.parse import unquote

import check_encoding
from paths import ROOT, SCRIPTS, SKILL
from apple_actions import ACTIONS, CONDITIONS
from build_shortcut import SETTINGS, VERBS, build
from shortcut_lib import BUILT_IN
from validate_shortcut import validate

IN_SKILL = "skills/ios-shortcuts/"
GUIDES = ["README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "docs/demo-walkthrough.md", IN_SKILL + "SKILL.md",
          IN_SKILL + "references/deployment-and-debugging.md", IN_SKILL + "references/file-format.md",
          IN_SKILL + "references/lint-rules.md", IN_SKILL + "THIRD_PARTY_NOTICES.md"]
# The changelog tells what used to be wrong, so it may name old commands and actions.
CURRENT = [name for name in GUIDES if name != "CHANGELOG.md"]


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as file:
        return file.read()


def blocks(text, language):
    return re.findall(r"^ *```%s\n(.*?)^ *```" % language, text, re.S | re.M)


def without_code(text):
    return re.sub(r"^ *```.*?^ *```", "", text, flags=re.S | re.M)


def anchors(text):
    """The anchors GitHub gives the headings of a page."""
    headings = re.findall(r"^#+ +(.+?) *$", without_code(text), re.M)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


def complaints(spec):
    """What the builder would report about a spec, for iPhone and for Mac."""
    plist = build(spec).to_plist()
    return ["%s %s" % (item["code"], item["message"]) for target in ("ios", "macos")
            for item in validate(plist, target).items if item["severity"] != "info" and item["code"] != "W_LITERAL_PLACEHOLDER"]


class Skill(unittest.TestCase):
    def setUp(self):
        self.text = read(IN_SKILL + "SKILL.md")
        self.front, self.body = self.text.split("---\n", 2)[1:]

    def field(self, name):
        match = re.search(r"^%s: *(?:>-\n)?((?:.+\n)(?:  .+\n)*)" % name, self.front, re.M)
        return " ".join(match.group(1).split())

    def test_header_follows_the_agent_skills_standard(self):
        names = re.findall(r"^([\w-]+):", self.front, re.M)
        self.assertLessEqual(set(names), {"name", "description", "license", "compatibility", "metadata", "allowed-tools"})
        self.assertEqual(self.field("name"), os.path.basename(SKILL))
        self.assertLessEqual(len(self.field("description")), 1024)
        self.assertLessEqual(len(self.field("compatibility")), 500)

    def test_fits_into_every_agent(self):
        self.assertLess(len(self.text.encode("utf-8")), 24000, "some agents cut the file there")
        self.assertLess(self.text.count("\n"), 500)

    def test_codex_shows_its_name_a_sentence_and_an_icon(self):
        fields = dict(re.findall(r'^  (\w+): "(.+)"$', read(IN_SKILL + "agents/openai.yaml"), re.M))
        self.assertEqual(fields["display_name"], "iOS Shortcuts")
        self.assertIn(len(fields["short_description"]), range(25, 65))
        self.assertIn("$ios-shortcuts", fields["default_prompt"])
        for icon in ("icon_small", "icon_large"):
            self.assertTrue(os.path.isfile(os.path.join(SKILL, fields[icon])), fields[icon])

    def test_table_lists_every_verb_with_its_fields(self):
        rows = re.findall(r"^\| `(\w+)` \| *(.*?) *\| .+ \|$", self.body.split("|---|---|---|")[1], re.M)
        listed = {verb: set(re.findall(r"`(\w+)`", takes)) for verb, takes in rows}
        self.assertEqual(listed, {verb: set(keys) - {"group"} for verb, (keys, _) in VERBS.items() if verb != "endblock"})

    def test_conditions_are_the_words_of_the_builder(self):
        sentence = re.search(r"A `condition` is one of: (.+?)\. ", " ".join(self.body.split())).group(1)
        words = re.sub(r" \(.*?\)", "", sentence).split(", ")
        self.assertEqual(set(words), set(CONDITIONS.values()) - {"is in the next", "is in the last", "is today"})

    def test_every_field_of_a_verb_reaches_the_schema(self):
        schema = json.loads(read(IN_SKILL + "assets/spec.schema.json"))
        step = schema["properties"]["actions"]["items"]
        self.assertEqual(set(schema["properties"]), {"$schema", "actions", *SETTINGS})
        self.assertEqual(set(step["properties"]["do"]["enum"]), set(VERBS))
        self.assertEqual(set(step["properties"]), {"do", "as"}.union(*(keys for keys, _ in VERBS.values())))

    def test_choices_of_the_schema_are_the_words_of_the_app(self):
        step = json.loads(read(IN_SKILL + "assets/spec.schema.json"))["properties"]["actions"]["items"]["properties"]
        for key, action, field in (("inputType", "ask", "WFInputType"), ("case", "text.changecase", "WFCaseType"), ("method", "downloadurl", "WFHTTPMethod")):
            self.assertEqual(set(step[key]["enum"]), set(ACTIONS["is.workflow.actions." + action]["fields"][field][1]), key)
        self.assertEqual(set(step["condition"]["anyOf"][0]["enum"]), set(CONDITIONS.values()) - {"is in the next", "is in the last"})


class Guides(unittest.TestCase):
    def test_links_lead_somewhere(self):
        for name in GUIDES:
            for link in re.findall(r"\]\((?!https?:|mailto:)([^)\s]+)\)", without_code(read(name))):
                path, _, anchor = link.partition("#")
                target = os.path.normpath(os.path.join(ROOT, os.path.dirname(name), unquote(path)) if path else os.path.join(ROOT, name))
                with self.subTest(guide=name, link=link):
                    self.assertTrue(os.path.exists(target))
                    if name.startswith(IN_SKILL):
                        self.assertTrue(target.startswith(os.path.normpath(SKILL)), "an installed skill is only this folder")
                    if anchor:
                        self.assertIn(anchor, anchors(read(target)))

    def test_commands_exist(self):
        options = {}
        for name in CURRENT:
            for script, rest in re.findall(r"([\w-]+\.py)\b([^\n`]*)", read(name)):
                with self.subTest(guide=name, script=script):
                    path = next(filter(os.path.exists, (os.path.join(SCRIPTS, script), os.path.join(ROOT, "tests", script))), None)
                    self.assertIsNotNone(path)
                    wanted = set(re.findall(r"(?<=\s)--[a-z][a-z-]+", rest))
                    if wanted and script not in options:
                        shown = subprocess.run([sys.executable, path, "--help"], capture_output=True, text=True, encoding="utf-8")
                        options[script] = set(re.findall(r"--[a-z][a-z-]+", shown.stdout))
                    self.assertLessEqual(wanted, options.get(script, set()))

    def test_examples_work_as_written(self):
        """A whole spec has to build, a single action after actions that give the results it uses. Other JSON only has to be JSON."""
        for name in CURRENT:
            for block in blocks(read(name), "json"):
                with self.subTest(guide=name, example=block):
                    example = json.loads(block)
                    if "do" in example:
                        used = set(re.findall(r"\{(\w+)\}", block)) - set(BUILT_IN)
                        before = [{"do": "ask", "prompt": "?", "as": each} for each in sorted(used)]
                        example = {"name": "Test", "actions": [*before, example, {"do": "show", "text": "Done"}]}
                    if "actions" in example:
                        self.assertEqual(complaints(example), [])

    def test_actions_exist(self):
        for name in CURRENT:
            for ident in set(re.findall(r"is\.workflow\.actions\.[\w.]*\w", read(name))):
                with self.subTest(guide=name):
                    self.assertIn(ident, ACTIONS)

    def test_every_code_of_the_checker_is_explained(self):
        code = r"\b[EWI]_[A-Z0-9_]+\b"
        self.assertEqual(set(re.findall(code, read(IN_SKILL + "references/lint-rules.md"))),
                         set(re.findall(code, read(IN_SKILL + "scripts/validate_shortcut.py"))))

    def test_example_specs_have_nothing_to_complain_about(self):
        specs = glob.glob(os.path.join(SKILL, "examples", "*.json"))
        self.assertTrue(specs)
        for path in specs:
            with self.subTest(spec=os.path.basename(path)):
                self.assertEqual(complaints(json.loads(read(path))), [])

    def test_the_walkthrough_shows_what_the_scripts_print(self):
        shown = re.findall(r"```bash\npython (.*)\n```\n\n```text\n((?:.+\n|\n)+?)```", read("docs/demo-walkthrough.md"))
        self.assertGreaterEqual(len(shown), 3)
        for command, output in shown:
            with self.subTest(command=command):
                done = subprocess.run([sys.executable, *shlex.split(command)], cwd=ROOT, stdout=subprocess.PIPE, encoding="utf-8")
                self.assertEqual(done.stdout, output)

    def test_every_text_file_is_clean_utf8(self):
        self.assertEqual(check_encoding.find_problems(), [])

    def test_the_license_travels_with_the_skill(self):
        self.assertEqual(read(IN_SKILL + "LICENSE"), read("LICENSE"))

    def test_one_version_everywhere(self):
        version = re.search(r'^  version: "(.+)"$', read(IN_SKILL + "SKILL.md"), re.M).group(1)
        self.assertEqual(re.search(r"^## \[(\d.*?)\]", read("CHANGELOG.md"), re.M).group(1), version)
        for name in CURRENT:
            for link in re.findall(r"vullki\.com/feedback/\S*?v=([\w.]+\w)", read(name)):
                self.assertEqual(link, version, name)


if __name__ == "__main__":
    unittest.main()
