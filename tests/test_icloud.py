#!/usr/bin/env python3
"""Tests for reading a shortcut from its iCloud link.

    python tests/test_icloud.py

Nothing leaves this machine: a small local server answers the way iCloud answered
for examples/Open First URL in Clipboard.shortcut on 2026-12-22.
"""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import StringIO
import json
import plistlib
import sys
import threading
import unittest
from unittest.mock import patch

import paths  # noqa: F401
import icloud
import inspect_shortcut
from shortcut_lib import ShortcutFileError, load_shortcut

LINK = "https://www.icloud.com/shortcuts/d0655090194b4d8f83da3698e53b4f1d"
SHORTCUT = {"WFWorkflowActions": [{"WFWorkflowActionIdentifier": "is.workflow.actions.showresult",
                                   "WFWorkflowActionParameters": {"Text": "Good morning"}}]}


class LocalICloud:
    """One shared shortcut, "Morning". Every other address is a 404."""

    def __init__(self):
        self.asked, self.pages = [], {}
        icloud_server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                icloud_server.asked.append(self.path)
                body = icloud_server.pages.get(self.path.partition("?")[0])
                self.send_response(200 if body is not None else 404)
                self.end_headers()
                self.wfile.write(body if body is not None else b'{"reason":"Not Found","error":true}')

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.share({"name": {"value": "Morning"}, "shortcut": {"value": {"downloadURL": self.url + "/B/copy/${f}?o=1"}}})
        self.pages["/B/copy/shortcut"] = plistlib.dumps(SHORTCUT, fmt=plistlib.FMT_BINARY)

    def share(self, fields):
        self.pages["/records/d0655090194b4d8f83da3698e53b4f1d"] = json.dumps({"fields": fields}).encode()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ReadLinks(unittest.TestCase):
    def setUp(self):
        self.icloud = LocalICloud()
        self.addCleanup(self.icloud.close)
        patcher = patch.object(icloud, "RECORDS", self.icloud.url + "/records/")
        patcher.start()
        self.addCleanup(patcher.stop)

    def refusal(self, link):
        with self.assertRaises(ShortcutFileError) as caught:
            load_shortcut(link)
        return str(caught.exception)

    def test_the_shortcut_and_the_name_it_is_shared_under(self):
        self.assertEqual(load_shortcut(LINK), {**SHORTCUT, "WFWorkflowName": "Morning"})
        self.assertEqual(self.icloud.asked, ["/records/d0655090194b4d8f83da3698e53b4f1d", "/B/copy/shortcut?o=1"])

    def test_every_way_the_link_is_written(self):
        for link in (LINK + "/", LINK + "?utm=x", LINK.replace("www.", ""), LINK.replace("https", "http"), " %s\n" % LINK,
                     "https://www.icloud.com/shortcuts/D0655090194B4D8F83DA3698E53B4F1D",
                     "https://www.icloud.com/shortcuts/api/records/d0655090194b4d8f83da3698e53b4f1d"):
            with self.subTest(link):
                self.assertEqual(load_shortcut(link)["WFWorkflowName"], "Morning")

    def test_a_link_that_leads_nowhere(self):
        self.assertIn("no shortcut behind this link", self.refusal(LINK[:-1] + "0"))

    def test_a_shortened_link(self):
        self.assertIn("not an iCloud link", self.refusal(LINK[:-5]))

    def test_another_website(self):
        self.assertIn("not an iCloud link", self.refusal("https://routinehub.co/shortcut/26044/"))
        self.assertEqual(self.icloud.asked, [])

    def test_no_connection(self):
        with patch.object(icloud, "RECORDS", "http://127.0.0.1:1/"):
            self.assertIn("could not reach", self.refusal(LINK))

    def test_answers_that_make_no_sense(self):
        copy = {"value": {"downloadURL": self.icloud.url + "/B/copy/${f}"}}
        for fields, body in (({}, b""), ({"shortcut": {}}, b""), ({"shortcut": copy}, b"<html>"), ({"shortcut": copy}, b"")):
            with self.subTest(fields=fields, body=body):
                self.icloud.share(fields)
                self.icloud.pages["/B/copy/shortcut"] = body
                self.assertIn("could not be read", self.refusal(LINK))

    def test_a_shortcut_that_never_ends(self):
        with patch.object(icloud, "MAX_SIZE", 20):
            self.assertIn("too large", self.refusal(LINK))

    def test_inspect_takes_a_link(self):
        said = StringIO()
        with patch.object(sys, "argv", ["inspect_shortcut.py", LINK]), redirect_stdout(said):
            inspect_shortcut.main()
        self.assertIn("Morning", said.getvalue())
        self.assertIn("Good morning", said.getvalue())


if __name__ == "__main__":
    unittest.main()
