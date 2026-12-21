"""Deterministic tests for the CLI routing and hosted signer contract."""
from contextlib import redirect_stdout, redirect_stderr
from email.message import Message
import hashlib
from io import BytesIO, StringIO
from pathlib import Path
import plistlib
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import sign_shortcut as sign


class Response(BytesIO):
    status = 200

    def __init__(self, data, checksum=None):
        super().__init__(data)
        self.headers = Message()
        self.headers["Content-Type"] = "application/octet-stream"
        self.headers["Content-Length"] = str(len(data))
        self.headers["X-Shortcut-Signed-SHA256"] = checksum or hashlib.sha256(data).hexdigest()


class Signing(unittest.TestCase):
    signed = b"AEA1synthetic-response"

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = Path(self.tmp.name) / "unsigned.shortcut"
        self.dest = Path(self.tmp.name) / "signed.shortcut"
        self.consent = Path(self.tmp.name) / "user-config" / "consent"
        self.source.write_bytes(plistlib.dumps({"WFWorkflowActions": []}, fmt=plistlib.FMT_BINARY))
        consent = patch.object(sign, "consent_file", return_value=self.consent)
        consent.start()
        self.addCleanup(consent.stop)

    def cli(self, *args):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            return sign.main([str(self.source), "-o", str(self.dest), *args])

    def test_linux_blocks_first_upload_without_consent(self):
        with patch.object(sign.sys, "platform", "linux"), patch.object(sign.sys.stdin, "isatty", return_value=False), patch.object(sign, "hosted_sign") as hosted:
            self.assertEqual(self.cli(), 1)
            hosted.assert_not_called()
            self.assertFalse(self.dest.exists())
            self.assertFalse(self.consent.exists())

    def test_windows_defaults_to_hosted_and_remembers_acceptance(self):
        with patch.object(sign.sys, "platform", "win32"), patch.object(sign, "hosted_sign", return_value=self.signed) as hosted:
            self.assertEqual(self.cli("--accept-hosted-upload"), 0)
            self.assertEqual(self.dest.read_bytes(), self.signed)
            self.dest.unlink()
            self.assertEqual(self.cli(), 0)
            self.assertEqual(hosted.call_count, 2)
            self.assertEqual(self.consent.read_bytes(), sign.CONSENT_VERSION)

    def test_native_success_never_uploads(self):
        with patch.object(sign.sys, "platform", "darwin"), patch.object(sign, "native_sign", return_value=self.signed) as native, patch.object(sign, "hosted_sign") as hosted:
            self.assertEqual(self.cli(), 0)
            native.assert_called_once()
            hosted.assert_not_called()
            self.assertFalse(self.consent.exists())

    def test_native_sign_in_fallback_and_native_override(self):
        with patch.object(sign.sys, "platform", "darwin"), patch.object(sign, "native_sign", return_value=None), patch.object(sign, "hosted_sign", return_value=self.signed) as hosted:
            self.assertEqual(self.cli("--backend", "native", "--accept-hosted-upload"), 1)
            hosted.assert_not_called()
            self.assertEqual(self.cli("--accept-hosted-upload"), 0)
            hosted.assert_called_once()

    def test_generic_native_failure_does_not_fall_back(self):
        with patch.object(sign.sys, "platform", "darwin"), patch.object(sign, "native_sign", side_effect=sign.SignError("Other failure")), patch.object(sign, "hosted_sign") as hosted:
            self.assertEqual(self.cli("--accept-hosted-upload"), 1)
            hosted.assert_not_called()

    def test_lint_error_blocks_hosted(self):
        self.source.write_bytes(plistlib.dumps({"WFWorkflowActions": ["not an action"]}))
        with patch.object(sign, "hosted_sign") as hosted:
            self.assertEqual(self.cli("--backend", "shortcuty", "--accept-hosted-upload"), 1)
            hosted.assert_not_called()
            self.assertFalse(self.dest.exists())

    def test_never_overwrites_and_never_widens_signing_mode(self):
        with patch.object(sign, "hosted_sign") as hosted:
            self.dest.write_bytes(b"preserve")
            self.assertEqual(self.cli("--backend", "shortcuty", "--accept-hosted-upload"), 1)
            self.assertEqual(self.dest.read_bytes(), b"preserve")
            self.dest.unlink()
            self.assertEqual(self.cli("--backend", "shortcuty", "--mode", "people-who-know-me", "--accept-hosted-upload"), 1)
            hosted.assert_not_called()

    def test_verify_http_checksum_body_and_endpoint(self):
        with patch.object(sign, "build_opener") as factory:
            factory.return_value.open.return_value = Response(self.signed)
            self.assertEqual(sign.hosted_sign(b"unsigned"), self.signed)
            request = factory.return_value.open.call_args.args[0]
            self.assertIsInstance(factory.call_args.args[0], sign.NoRedirect)
            self.assertEqual(request.full_url, sign.URL)
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.data, b"unsigned")

    def test_reject_corrupt_or_unverified_body(self):
        with patch.object(sign, "build_opener") as factory:
            for bad in (Response(self.signed, "0" * 64), Response(b"error page")):
                with self.subTest():
                    factory.return_value.open.return_value = bad
                    with self.assertRaises(sign.SignError):
                        sign.hosted_sign(b"unsigned")

    def test_only_login_errors_trigger_hosted_fallback(self):
        self.assertTrue(sign.SIGN_IN.search("You are not signed in to iCloud."))
        self.assertFalse(sign.SIGN_IN.search("iCloud signing service not available."))


if __name__ == "__main__":
    unittest.main()
