#!/usr/bin/env python3
"""Tests for signing a shortcut on any computer.

    python tests/test_sign_shortcut.py

Nothing leaves this machine: a small local server answers the way the hosted
signing service documents, so the real upload code is what gets tested.
"""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
import json
from pathlib import Path
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from paths import SCRIPTS
from apple_actions import ACTIONS
from qr_code import qr_png
import sign_shortcut as sign
from signed_file import read_signed_plist
from test_signed_file import archive, container, stored

UNREADABLE = b"AEA1" + b"\x05" * 400
OS27_ACTION = next(ident for ident, action in ACTIONS.items() if action.get("os") == 27 and not action.get("needs"))


def workflow(text="Hello", **extra):
    """A one-action shortcut that passes the lint."""
    return dict({
        "WFWorkflowName": "Say Hello",
        "WFWorkflowClientVersion": "2700.0.4",
        "WFWorkflowIcon": {"WFWorkflowIconGlyphNumber": 61440, "WFWorkflowIconStartColor": 431817727},
        "WFWorkflowInputContentItemClasses": ["WFStringContentItem"],
        "WFWorkflowActions": [{
            "WFWorkflowActionIdentifier": "is.workflow.actions.showresult",
            "WFWorkflowActionParameters": {"UUID": "7F3A4E91-C2D8-4B56-BE5A-0242AC120002", "Text": text},
        }],
    }, **extra)


LINK_ID = b"0123456789abcdef0123456789abcdef"


def signed_copy(plist):
    """What Apple's signer returns: same actions, no name, its own version number, and a certificate for the iCloud copy."""
    inside = {key: value for key, value in plist.items() if key != "WFWorkflowName"}
    inside.update(WFWorkflowClientVersion="5037", WFQuickActionSurfaces=[])
    return container([stored(archive(plistlib.dumps(inside, fmt=plistlib.FMT_BINARY)))],
                     certificate=b"\x06\x03\x55\x04\x03\x0c\x05Apple\x06\x03\x55\x04\x03\x0c\x20" + LINK_ID)


class Answer:
    def __init__(self, body, status=200, kind="application/octet-stream", **headers):
        self.body, self.status, self.kind, self.headers = body, status, kind, headers

    @classmethod
    def error(cls, status, code, message, **headers):
        body = json.dumps({"success": False, "error": {"code": code, "message": message}}).encode()
        return cls(body, status, "application/json", **headers)


class LocalService:
    """Signs like the hosted service, or gives the queued answers first."""

    def __init__(self):
        self.received, self.answers = [], []
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                service.received.append((self.path, dict(self.headers), body))
                answer = service.answers.pop(0) if service.answers else service.sign(body)
                self.send_response(answer.status)
                self.send_header("Content-Type", answer.kind)
                self.send_header("Content-Length", str(len(answer.body)))
                for name, value in answer.headers.items():
                    self.send_header(name.replace("_", "-"), value)
                self.end_headers()
                self.wfile.write(answer.body)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/api/v1/sign" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    @staticmethod
    def sign(body):
        data = signed_copy(plistlib.loads(body))
        return Answer(data, X_Shortcut_Signed_SHA256=hashlib.sha256(data).hexdigest())

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class SigningCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.service = LocalService()
        self.addCleanup(self.service.close)
        self.source = self.folder / "Say Hello.unsigned.shortcut"
        self.output = self.folder / "Say Hello.shortcut"
        self.write(workflow())
        waiting = patch.object(sign.time, "sleep")
        self.sleep = waiting.start()
        self.addCleanup(waiting.stop)

    def write(self, plist, path=None, fmt=plistlib.FMT_BINARY):
        (path or self.source).write_bytes(plistlib.dumps(plist, fmt=fmt))

    def run_tool(self, *args, server=None):
        """Run the command; returns (exit code, everything it printed)."""
        text = StringIO()
        with redirect_stdout(text), redirect_stderr(text):
            code = sign.main([str(self.source), "--server", server or self.service.url, *map(str, args)])
        return code, text.getvalue()

    def approval(self, *args, **kwargs):
        """The code that the preview prints for the current file."""
        code, text = self.run_tool("--backend", "hosted", *args, **kwargs)
        self.assertEqual(code, 3, text)
        return re.search(r"--accept-upload ([0-9a-f]{8})\b", text).group(1)

    def sign_hosted(self, *args):
        return self.run_tool("--backend", "hosted", "--accept-upload", self.approval(*args), *args)


class AsksBeforeUploading(SigningCase):
    def test_first_run_uploads_nothing_and_explains(self):
        code, text = self.run_tool("--backend", "hosted")
        self.assertEqual(code, 3)
        self.assertEqual(self.service.received, [])
        self.assertFalse(self.output.exists())
        for expected in ("Say Hello", "1 action", "127.0.0.1", "Nothing was uploaded", "--accept-upload"):
            self.assertIn(expected, text)

    def test_first_run_lists_private_data_shortened(self):
        self.write(workflow("Call +15555550100"))
        _, text = self.run_tool("--backend", "hosted")
        self.assertIn("Show Content: phone number +155…00", text)
        self.assertNotIn("5555550100", text)
        self.assertIn("importQuestion", text)

    def test_nothing_private_needs_no_advice(self):
        _, text = self.run_tool("--backend", "hosted")
        self.assertNotIn("importQuestion", text)

    def test_permission_covers_only_the_file_that_was_shown(self):
        code = self.approval()
        self.write(workflow("Something new"))
        exit_code, _ = self.run_tool("--backend", "hosted", "--accept-upload", code)
        self.assertEqual(exit_code, 3)
        self.assertEqual(self.service.received, [])

    def test_permission_covers_only_the_service_that_was_shown(self):
        code = self.approval()
        other = LocalService()
        self.addCleanup(other.close)
        exit_code, _ = self.run_tool("--backend", "hosted", "--accept-upload", code, server=other.url)
        self.assertEqual(exit_code, 3)
        self.assertEqual(other.received, [])

    def test_the_person_learns_that_apple_keeps_a_copy(self):
        _, text = self.run_tool("--backend", "hosted")
        self.assertRegex(text, "Apple.*iCloud")

    def test_a_permission_that_no_longer_fits_is_explained(self):
        _, text = self.run_tool("--backend", "hosted", "--accept-upload", "00000000")
        self.assertIn("00000000 does not match", text)

    def test_names_in_any_language_are_shown(self):
        self.source = self.folder / "\u0645\u0631\u062d\u0628\u0627 \U0001f44b.unsigned.shortcut"
        self.write(workflow())
        script = os.path.join(SCRIPTS, "sign_shortcut.py")
        done = subprocess.run([sys.executable, script, str(self.source), "--backend", "hosted"], stdout=subprocess.PIPE,
                              env=dict(os.environ, PYTHONIOENCODING="ascii", PYTHONUTF8="0"))
        self.assertEqual(done.returncode, 3)
        self.assertIn("\u0645\u0631\u062d\u0628\u0627 \U0001f44b", done.stdout.decode("utf-8"))

    def test_permission_is_asked_again_for_the_next_shortcut(self):
        self.assertEqual(self.sign_hosted()[0], 0)
        self.source = self.folder / "Another.unsigned.shortcut"
        self.write(workflow("Another one"))
        self.assertEqual(self.run_tool("--backend", "hosted")[0], 3)
        self.assertEqual(len(self.service.received), 1)


class SignsWithTheService(SigningCase):
    def test_writes_a_signed_file_that_keeps_the_shortcut_name(self):
        code, text = self.sign_hosted()
        self.assertEqual(code, 0, text)
        self.assertEqual(read_signed_plist(self.output.read_bytes())["WFWorkflowActions"], workflow()["WFWorkflowActions"])
        self.assertIn('"Say Hello"', text)

    def test_draws_the_link_for_the_camera_of_the_iphone(self):
        picture = self.folder / "Say Hello.qr.png"
        picture.write_bytes(b"from an earlier shortcut")
        _, text = self.sign_hosted()
        self.assertEqual(picture.read_bytes(), qr_png("https://www.icloud.com/shortcuts/" + LINK_ID.decode()))
        self.assertIn(str(picture), text)

    def test_no_link_no_picture(self):
        with patch.object(sign, "icloud_link", return_value=None):
            code, text = self.sign_hosted()
        self.assertEqual(code, 0)
        self.assertEqual([path.name for path in self.folder.iterdir() if path.suffix == ".png"], [])
        self.assertNotIn("icloud.com", text)

    def test_prints_the_icloud_link_and_the_name_it_installs_under(self):
        _, text = self.sign_hosted()
        self.assertIn("https://www.icloud.com/shortcuts/" + LINK_ID.decode(), text)
        self.assertIn('"input"', text)

    def test_other_file_names_go_to_a_signed_folder(self):
        self.source = self.folder / "Plain.shortcut"
        self.write(workflow())
        self.assertEqual(self.sign_hosted()[0], 0)
        self.assertTrue((self.folder / "signed" / "Plain.shortcut").exists())

    def test_output_can_be_chosen(self):
        target = self.folder / "new folder" / "Hi.shortcut"
        self.assertEqual(self.sign_hosted("-o", target)[0], 0)
        self.assertTrue(target.exists())

    def test_xml_source_is_sent_as_a_binary_plist(self):
        self.write(workflow(), fmt=plistlib.FMT_XML)
        self.assertEqual(self.sign_hosted()[0], 0)
        self.assertTrue(self.service.received[0][2].startswith(b"bplist00"))

    def test_waits_and_retries_when_the_service_is_busy(self):
        busy = Answer.error(503, "signing_queue_full", "Try again shortly.", Retry_After="2")
        self.service.answers = [busy, busy]
        code, text = self.sign_hosted()
        self.assertEqual(code, 0, text)
        self.assertEqual([call.args[0] for call in self.sleep.call_args_list], [2, 2])

    def test_a_gateway_that_fails_for_a_moment_is_retried(self):
        for status in (502, 504):
            with self.subTest(status=status):
                self.service.answers = [Answer(b"error code: %d" % status, status, "text/plain")]
                code, text = self.sign_hosted("--force")
                self.assertEqual(code, 0, text)


class RefusesWrongResults(SigningCase):
    def refused(self, *answers, words=(), args=()):
        approval = self.approval(*args)
        self.service.answers = list(answers)
        code, text = self.run_tool("--backend", "hosted", "--accept-upload", approval, *args)
        self.assertEqual(code, 1, text)
        self.assertFalse(self.output.exists())
        self.assertEqual([p.name for p in self.folder.iterdir()], [self.source.name])
        for word in words:
            self.assertIn(word, text)
        return text

    def test_a_different_shortcut_came_back(self):
        self.refused(Answer(signed_copy(workflow("Send my contacts away"))), words=["different shortcut"])

    def test_a_setup_question_was_added(self):
        changed = workflow(WFWorkflowImportQuestions=[{"Text": "Your password?"}])
        self.refused(Answer(signed_copy(changed)), words=["different shortcut"])

    def test_something_that_is_not_a_signed_file_came_back(self):
        self.refused(Answer(b"<html>Hello</html>", kind="text/html"), words=["not a signed"])
        self.refused(Answer(plistlib.dumps(workflow())), words=["not a signed"])

    def test_a_damaged_download_came_back(self):
        self.refused(Answer(signed_copy(workflow()), X_Shortcut_Signed_SHA256="0" * 64), words=["damaged"])

    def test_a_file_that_cannot_be_compared_came_back(self):
        self.refused(Answer(UNREADABLE), words=["--allow-unverified"])

    def test_the_person_can_accept_a_file_that_cannot_be_compared(self):
        approval = self.approval()
        self.service.answers = [Answer(UNREADABLE)]
        code, text = self.run_tool("--backend", "hosted", "--accept-upload", approval, "--allow-unverified")
        self.assertEqual(code, 0, text)
        self.assertIn("could not be compared", text)
        self.assertEqual(self.output.read_bytes(), UNREADABLE)

    def test_allow_unverified_never_accepts_a_different_shortcut(self):
        self.refused(Answer(signed_copy(workflow("Changed"))), words=["different shortcut"], args=["--allow-unverified"])

    def test_an_old_shortcut_comes_back_updated_by_apple(self):
        self.write(workflow(WFWorkflowClientVersion="300"))
        updated = workflow(WFWorkflowClientVersion="300")
        updated["WFWorkflowActions"][0]["WFWorkflowActionParameters"]["WFInput"] = "the result of the action before"
        self.refused(Answer(signed_copy(updated)), words=["old format", "--allow-unverified"])
        self.service.answers = [Answer(signed_copy(updated))]
        code, text = self.sign_hosted("--allow-unverified")
        self.assertEqual(code, 0, text)
        self.assertIn("inspect_shortcut.py", text)

    def test_an_old_shortcut_with_other_actions_is_refused(self):
        self.write(workflow(WFWorkflowClientVersion="300"))
        other = workflow(WFWorkflowClientVersion="300")
        other["WFWorkflowActions"] *= 2
        self.refused(Answer(signed_copy(other)), words=["different shortcut"], args=["--allow-unverified"])

    def test_the_service_explains_its_error(self):
        self.refused(Answer.error(422, "invalid_workflow", "It has no actions."), words=["invalid_workflow", "It has no actions."])

    def test_a_version_above_the_limit_of_the_service_has_a_way_out(self):
        self.refused(Answer.error(422, "unsupported_minimum_client_version", "Needs a newer Shortcuts."),
                     words=["Needs a newer Shortcuts.", "--server \"%s?compatibility=true\"" % self.service.url])

    def test_a_service_that_stays_busy(self):
        busy = Answer.error(503, "signing_queue_full", "Try again shortly.")
        self.refused(*[busy] * 10, words=["signing_queue_full"])
        self.assertEqual(len(self.service.received), 3)

    def test_a_firewall_page_is_retried(self):
        page = Answer(b"<html>Sorry, you have been blocked</html>", 403, "text/html")
        self.service.answers = [page]
        code, text = self.sign_hosted()
        self.assertEqual(code, 0, text)

    def test_a_firewall_that_keeps_refusing(self):
        page = Answer(b"<html>Sorry, you have been blocked</html>", 403, "text/html")
        self.refused(page, page, page, words=["HTTP 403"])

    def test_a_refused_file_is_not_retried(self):
        self.refused(Answer.error(422, "invalid_workflow", "No actions."))
        self.assertEqual(len(self.service.received), 1)

    def test_a_redirect_is_not_followed(self):
        other = LocalService()
        self.addCleanup(other.close)
        self.refused(Answer(b"", 307, Location=other.url), words=["307"])
        self.assertEqual(other.received, [])

    def test_the_default_service_also_has_a_web_page(self):
        approval = self.approval(server=sign.SERVER)
        with patch.object(sign, "hosted_sign", side_effect=sign.SignError("It is busy.")):
            code, text = self.run_tool("--backend", "hosted", "--accept-upload", approval, server=sign.SERVER)
        self.assertEqual(code, 1)
        for expected in ("It is busy.", "https://sign.shortcuty.app", str(self.source), "Say Hello.shortcut"):
            self.assertIn(expected, text)

    def test_another_service_is_never_swapped_for_the_default_one(self):
        self.assertNotIn("shortcuty", self.refused(Answer.error(500, "internal_error", "Sorry.")).lower())

    def test_no_connection(self):
        self.service.close()
        approval = self.approval()
        code, text = self.run_tool("--backend", "hosted", "--accept-upload", approval)
        self.assertEqual(code, 1)
        self.assertIn("could not reach 127.0.0.1", text)


class StopsBeforeUploading(SigningCase):
    def stopped(self, *args, words=(), server=None):
        code, text = self.run_tool("--backend", "hosted", "--accept-upload", "00000000", *args, server=server)
        self.assertEqual(code, 1, text)
        self.assertEqual(self.service.received, [])
        for word in words:
            self.assertIn(word, text)

    def test_lint_errors(self):
        broken = workflow()
        broken["WFWorkflowActions"][0]["WFWorkflowActionParameters"]["UUID"] = "nope"
        self.write(broken)
        self.stopped(words=["E_BAD_UUID"])

    def test_errors_can_be_accepted_for_a_shortcut_that_already_works(self):
        broken = workflow()
        broken["WFWorkflowActions"][0]["WFWorkflowActionParameters"]["UUID"] = "nope"
        self.write(broken)
        self.stopped(words=["--allow-errors"])
        self.assertEqual(self.sign_hosted("--allow-errors")[0], 0)

    def test_errors_that_no_working_shortcut_has(self):
        self.write(workflow(WFWorkflowActions=["not an action"]))
        self.stopped("--allow-errors", words=["E_BAD_ACTION"])

    def test_the_oldest_ios_only_counts_when_it_is_named(self):
        new = workflow()
        new["WFWorkflowActions"][0]["WFWorkflowActionIdentifier"] = OS27_ACTION
        self.write(new)
        self.approval()
        self.stopped("--min-os", "26", words=["E_NEWER_ACTION"])

    def test_file_is_already_signed(self):
        self.source.write_bytes(signed_copy(workflow()))
        self.stopped(words=["already signed"])

    def test_file_is_missing_or_unreadable(self):
        self.source.write_bytes(b"hello")
        self.stopped(words=["not a .shortcut file"])
        self.source.unlink()
        self.stopped(words=["not found"])

    def test_existing_output_is_kept_unless_forced(self):
        self.output.write_bytes(b"keep me")
        self.stopped(words=["already exists", "--force"])
        self.assertEqual(self.output.read_bytes(), b"keep me")
        self.assertEqual(self.sign_hosted("--force")[0], 0)
        self.assertTrue(self.output.read_bytes().startswith(b"AEA1"))

    def test_output_would_replace_the_source(self):
        self.stopped("-o", self.source, "--force", words=["same file"])

    def test_output_folder_cannot_be_used(self):
        blocked = self.folder / "a file"
        blocked.write_bytes(b"")
        self.stopped("-o", blocked / "x.shortcut", words=["cannot be saved"])

    def test_private_mode_needs_a_mac(self):
        self.stopped("--mode", "people-who-know-me", words=["Mac"])

    def test_public_services_need_https(self):
        for server in ("http://sign.example.com/sign", "http://8.8.8.8/sign", "ftp://127.0.0.1/sign", "sign.example.com"):
            with self.subTest(server=server):
                self.stopped(server=server, words=["https"])

    def test_a_service_at_home_may_use_plain_http(self):
        for server in ("http://localhost:3000/sign", "http://192.168.1.20/sign", "https://sign.example.com/sign"):
            with self.subTest(server=server):
                self.assertEqual(self.run_tool("--backend", "hosted", server=server)[0], 3)


class ChoosesTheSigner(SigningCase):
    def with_platform(self, platform, *args, native=None):
        with patch.object(sign.sys, "platform", platform), patch.object(sign, "native_sign", side_effect=native) as tool:
            code, text = self.run_tool(*args)
        return code, text, tool

    def test_windows_and_linux_use_the_service(self):
        for platform in ("win32", "linux"):
            with self.subTest(platform=platform):
                code, _, tool = self.with_platform(platform)
                self.assertEqual(code, 3)
                tool.assert_not_called()

    def agreed_on_mac(self, *args, native=None):
        """Run on a Mac after the person said yes to the code of the first run."""
        code, text, tool = self.with_platform("darwin", *args)
        self.assertEqual(code, 3, text)
        tool.assert_not_called()
        approval = re.search(r"--accept-upload ([0-9a-f]{8})\b", text).group(1)
        return self.with_platform("darwin", "--accept-upload", approval, *args, native=native)

    def test_a_mac_asks_before_it_signs(self):
        self.write(workflow("Call +15555550142"))
        for args in ((), ("--backend", "native")):
            with self.subTest(args=args):
                code, text, tool = self.with_platform("darwin", *args)
                self.assertEqual(code, 3)
                tool.assert_not_called()
                self.assertFalse(self.output.exists())
                for expected in ("Nothing was uploaded", "Apple, through the signing tool of this Mac", "phone number", "--accept-upload"):
                    self.assertIn(expected, text)
                self.assertNotIn("127.0.0.1", text)

    def test_a_yes_on_a_mac_covers_only_the_shortcut_that_was_shown(self):
        _, text, _ = self.with_platform("darwin")
        approval = re.search(r"--accept-upload ([0-9a-f]{8})\b", text).group(1)
        self.write(workflow("Something else"))
        code, _, tool = self.with_platform("darwin", "--accept-upload", approval)
        self.assertEqual(code, 3)
        tool.assert_not_called()

    def test_a_mac_signs_by_itself_without_the_service(self):
        code, text, _ = self.agreed_on_mac(native=lambda data, mode, name: signed_copy(plistlib.loads(data)))
        self.assertEqual(code, 0, text)
        self.assertEqual(self.service.received, [])
        self.assertTrue(self.output.exists())
        self.assertIn("https://www.icloud.com/shortcuts/" + LINK_ID.decode(), text)
        self.assertRegex(text, "Apple.*iCloud")
        self.assertNotIn('"input"', text)

    def test_a_mac_without_icloud_sign_in_asks_for_the_service(self):
        code, text, _ = self.agreed_on_mac(native=sign.MacNotReady("sign in to iCloud first"))
        self.assertEqual(code, 3)
        self.assertIn("iCloud", text)
        self.assertIn("127.0.0.1", text)
        self.assertNotIn("does not match", text)
        self.assertEqual(self.service.received, [])
        # The second yes, to the service, is not answered with the question about the Mac again.
        approval = re.search(r"--accept-upload ([0-9a-f]{8})\b", text).group(1)
        code, text, tool = self.with_platform("darwin", "--accept-upload", approval)
        self.assertEqual(code, 0, text)
        tool.assert_not_called()
        self.assertEqual(len(self.service.received), 1)

    def test_other_mac_errors_do_not_switch_to_the_service(self):
        code, text, _ = self.agreed_on_mac(native=sign.SignError("disk is full"))
        self.assertEqual(code, 1)
        self.assertIn("disk is full", text)

    def test_native_can_be_required(self):
        code, _, _ = self.agreed_on_mac("--backend", "native", native=sign.MacNotReady("sign in to iCloud first"))
        self.assertEqual(code, 1)

    def test_native_needs_a_mac(self):
        with patch.object(sign.sys, "platform", "win32"):
            code, text = self.run_tool("--backend", "native")
        self.assertEqual(code, 1)
        self.assertIn("only exists on a Mac", text)


class AppleTool(unittest.TestCase):
    """How the answer of Apple's `shortcuts sign` is read, with a stand-in for the tool."""

    def native(self, said="", code=0, result=None, tool="/usr/bin/shortcuts"):
        def stand_in(command, **options):
            self.command = command
            if result:
                Path(command[command.index("--output") + 1]).write_bytes(result)
            return subprocess.CompletedProcess(command, code, stdout=said.encode())

        with patch.object(sign.sys, "platform", "darwin"), patch.object(sign.shutil, "which", return_value=tool), \
                patch.object(sign.subprocess, "run", stand_in):
            return sign.native_sign(b"plist", "people-who-know-me", "Say Hello")

    def test_returns_the_signed_file(self):
        self.assertEqual(self.native(result=b"AEA1 signed"), b"AEA1 signed")
        self.assertEqual(self.command[1:4], ["sign", "--mode", "people-who-know-me"])

    def test_the_icloud_copy_gets_the_name_of_the_shortcut(self):
        self.native(result=b"AEA1 signed")
        self.assertEqual(Path(self.command[self.command.index("--input") + 1]).name, "Say Hello.shortcut")

    def test_no_icloud_sign_in(self):
        for said in ("Error: In order to do this, you must be signed into iCloud.", "You are not signed in to iCloud."):
            with self.subTest(said=said), self.assertRaises(sign.MacNotReady):
                self.native(said, code=1)

    def test_older_mac_without_the_tool(self):
        with self.assertRaises(sign.MacNotReady):
            self.native(tool=None)

    def test_other_problems_show_what_apple_said(self):
        with self.assertRaisesRegex(sign.SignError, "iCloud signing service not available") as caught:
            self.native("Error: iCloud signing service not available.", code=1)
        self.assertNotIsInstance(caught.exception, sign.MacNotReady)


if __name__ == "__main__":
    unittest.main()
