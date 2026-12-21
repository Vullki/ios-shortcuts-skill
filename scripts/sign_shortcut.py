"""Lint and sign an Apple Shortcut. Native on macOS; hosted on other platforms."""
import argparse
import hashlib
import hmac
from http.client import HTTPException
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.parsers.expat import ExpatError

from validate_shortcut import validate

URL = "https://sign.shortcuty.app/api/v1/sign"
MAX_INPUT = 25 * 1024 * 1024
MAX_OUTPUT = 64 * 1024 * 1024
CONSENT_VERSION = b"shortcuty-hosted-signing-v1\n"
SIGN_IN = re.compile(
    r"(?:not signed in|sign in|sign into|sign-in|log in|not logged in|no (?:icloud|apple) account)"
    r"[^\n]{0,70}(?:icloud|apple)|(?:icloud|apple (?:id|account))[^\n]{0,70}"
    r"(?:not signed in|sign in|sign-in|required|log in|not logged in)",
    re.IGNORECASE,
)


class SignError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A redirect must never send the contents to a different recipient.
        return None


def read_limited(path, size):
    with path.open("rb") as f:
        data = f.read(size + 1)
    if len(data) > size:
        raise SignError("File exceeds the supported size for this signing command.")
    return data


def private_write(path, data, *, overwrite=False):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(prefix=".shortcut-sign-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if overwrite:
            os.replace(temporary, path)
        else:
            # Atomic publish, without following symlinks or overwriting an existing file.
            os.link(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def consent_file():
    base = (os.environ.get("LOCALAPPDATA") if os.name == "nt"
            else os.environ.get("XDG_CONFIG_HOME"))
    return (Path(base) if base else Path.home() / ".config") / "ios-shortcuts-skill" / "hosted-signing-consent"


def ensure_consent(accept=False):
    path = consent_file()
    if path.is_file() and path.stat().st_size == len(CONSENT_VERSION) and path.read_bytes() == CONSENT_VERSION:
        return
    message = ("Hosted signing uploads the complete unsigned shortcut to Shortcuty. "
               "Check it for passwords, API keys, and other private content.")
    print(message, file=sys.stderr)
    if not accept:
        if not sys.stdin.isatty():
            raise SignError("After the user agrees to the upload, rerun with --accept-hosted-upload.")
        if input("Allow Shortcuty signing now and remember this choice? [y/N] ").strip().lower() not in {"y", "yes"}:
            raise SignError("Upload declined. Nothing was sent.")
    private_write(path, CONSENT_VERSION, overwrite=True)


def hosted_sign(data):
    request = Request(URL, data=data, method="POST",
                      headers={"Content-Type": "application/octet-stream",
                               "Accept": "application/octet-stream"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=180) as res:
            size = res.headers.get("Content-Length")
            if (res.status != 200 or res.headers.get_content_type() != "application/octet-stream"
                    or size and (not size.isdecimal() or int(size) > MAX_OUTPUT)):
                raise SignError("Shortcuty did not return a supported signing response.")
            digest = res.headers.get("X-Shortcut-Signed-SHA256", "")
            if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                raise SignError("Shortcuty did not provide a valid signed-file checksum.")
            out = res.read(MAX_OUTPUT + 1)
            if (len(out) > MAX_OUTPUT or not out.startswith(b"AEA1")
                    or size and len(out) != int(size)
                    or not hmac.compare_digest(hashlib.sha256(out).hexdigest(), digest.lower())):
                raise SignError("Signed output failed integrity checks. No file written.")
            return out
    except HTTPError as exc:
        code = exc.code
        exc.close()
        raise SignError("Shortcuty signing returned HTTP %s. No file written." % code) from None
    except (URLError, TimeoutError, OSError, HTTPException) as exc:
        raise SignError("Could not complete the request to Shortcuty. No file written.") from exc


def native_sign(data, mode):
    executable = shutil.which("shortcuts")
    if not executable:
        raise SignError("The native shortcuts command is unavailable; use --backend shortcuty if desired.")
    with tempfile.TemporaryDirectory(prefix="shortcut-sign-") as tmp:
        source, output = Path(tmp) / "input.shortcut", Path(tmp) / "signed.shortcut"
        source.write_bytes(data)
        result = subprocess.run(
            [executable, "sign", "--mode", mode, "--input", str(source), "--output", str(output)],
            capture_output=True, text=True, errors="replace", timeout=180,
        )
        if result.returncode:
            if SIGN_IN.search(result.stderr + "\n" + result.stdout):
                return None
            raise SignError("Native Shortcuts signing failed. Run the native command directly for diagnostics.")
        signed = read_limited(output, MAX_OUTPUT)
        if not signed.startswith(b"AEA1"):
            raise SignError("Native Shortcuts did not produce a signed file.")
        return signed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("input", type=Path)
    p.add_argument("-o", "--output", required=True, type=Path)
    p.add_argument("--backend", choices=["auto", "native", "shortcuty"], default="auto")
    p.add_argument("--mode", choices=["anyone", "people-who-know-me"], default="anyone")
    p.add_argument("--target", choices=["ios", "macos", "both"], default="ios")
    p.add_argument("--min-os", type=int, default=26)
    p.add_argument("--accept-hosted-upload", action="store_true",
                   help="Record the user's explicit acceptance after disclosing the first hosted upload.")
    args = p.parse_args(argv)
    try:
        if args.input.resolve() == args.output.resolve() or os.path.lexists(args.output):
            raise SignError("Choose a new output path; no existing file will be replaced.")
        data = read_limited(args.input, MAX_INPUT)
        if data.startswith(b"AEA1"):
            raise SignError("Input is already signed. Provide the unsigned workflow for linting.")
        finding = validate(plistlib.loads(data), args.target, args.min_os)
        errors = finding.by("error")
        if errors:
            raise SignError("Lint failed (%d errors). Run validate_shortcut.py for details." % len(errors))
        native = args.backend == "native" or (args.backend == "auto" and sys.platform == "darwin")
        if args.backend == "native" and sys.platform != "darwin":
            raise SignError("Native signing is available only on macOS.")
        if native:
            signed = native_sign(data, args.mode)
            if signed is not None:
                private_write(args.output, signed)
                print("Signed with macOS:", args.output)
                return 0
            if args.backend != "auto" or args.mode != "anyone":
                raise SignError("Native signing requires Apple Account sign-in.")
            print("Native signing requires Apple Account sign-in; trying hosted signing.", file=sys.stderr)
        if args.mode != "anyone":
            raise SignError("Shortcuty only supports anyone signing. No file was uploaded.")
        ensure_consent(args.accept_hosted_upload)
        signed = hosted_sign(data)
        private_write(args.output, signed)
        print("Signed with Shortcuty:", args.output)
        return 0
    except (SignError, plistlib.InvalidFileException, ExpatError, OSError, EOFError, ValueError,
            subprocess.TimeoutExpired) as exc:
        print("Signing failed:", str(exc) if isinstance(exc, SignError) else type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
