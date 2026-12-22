"""sign_shortcut.py — sign a shortcut so an iPhone or iPad can install it, on any OS.

    python sign_shortcut.py "Say Hello.unsigned.shortcut"

A Mac that is signed in to iCloud signs with Apple's own tool. Everywhere else a
free web service does it (Shortcuty by default, or another one with --server).
Both put a copy online, so both need the person's approval: the first run sends
nothing, shows what would be sent, and prints the code that the second run needs.

Either way Apple keeps a copy on iCloud. Its link installs the shortcut too, and
"Say Hello.qr.png" is that link for the camera of the iPhone.

Exit codes: 0 signed, 1 not signed, 3 waiting for approval.
"""
from __future__ import annotations

import argparse
import hashlib
from http.client import HTTPException
import ipaddress
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from private_data import find_private_data  # noqa: E402
from qr_code import qr_png  # noqa: E402
from shortcut_lib import ShortcutFileError, has_old_format, installed_name, load_shortcut  # noqa: E402
from signed_file import MAGIC, SignedFileError, icloud_link, read_signed_plist  # noqa: E402
from validate_shortcut import name_of, validate  # noqa: E402

SERVER = "https://sign.shortcuty.app/api/v1/sign"
WEB_PAGE = "https://sign.shortcuty.app"
MAX_UPLOAD = 25 * 1024 * 1024
MAX_DOWNLOAD = 64 * 1024 * 1024
TIMEOUT = 180
ATTEMPTS = 3
RETRY_ON = (403, 429, 502, 503, 504)   # its firewall sometimes refuses a program at first; the others mean "busy"

# What decides how a shortcut behaves. Signing must return all of it unchanged.
BEHAVIOUR = ("WFWorkflowActions", "WFWorkflowImportQuestions", "WFWorkflowTypes", "WFWorkflowNoInputBehavior",
             "WFWorkflowInputContentItemClasses", "WFWorkflowOutputContentItemClasses")
SIGN_IN = re.compile(r"\b(?:sign|signed|log|logged)[ -]?in(?:to)?\b[^\n]*(?:icloud|apple)"
                     r"|(?:icloud|apple)[^\n]*\b(?:sign|signed|log|logged)[ -]?in\b", re.IGNORECASE)


class SignError(Exception):
    """The shortcut was not signed; the message says why."""


class MacNotReady(SignError):
    """This Mac cannot sign yet, but the web service still can."""


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="the unsigned .shortcut or .plist file")
    parser.add_argument("-o", "--output", type=Path, help="the signed file; its name becomes the name on the iPhone")
    parser.add_argument("--accept-upload", metavar="CODE", help="the code from the first run, after the person agreed")
    parser.add_argument("--backend", choices=["auto", "native", "hosted"], default="auto",
                        help="native: Apple's tool on a Mac. hosted: the web service. auto: native if possible")
    parser.add_argument("--server", default=SERVER, help="signing service to use (default: %(default)s)")
    parser.add_argument("--mode", choices=["anyone", "people-who-know-me"], default="anyone",
                        help="who can install it; people-who-know-me needs a Mac")
    parser.add_argument("--target", choices=["ios", "macos", "both"], default="ios", help="platform for the lint")
    parser.add_argument("--min-os", type=int, help="oldest OS version the shortcut has to run on, for the lint")
    parser.add_argument("--allow-errors", action="store_true",
                        help="sign although the lint finds errors, for a shortcut that already works on an iPhone")
    parser.add_argument("--force", action="store_true", help="replace the output file if it exists")
    parser.add_argument("--allow-unverified", action="store_true",
                        help="keep a signed file that cannot be compared with the original")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except (SignError, ShortcutFileError) as exc:
        print("Not signed. %s" % exc, file=sys.stderr)
        return 1


def run(args):
    plist = load_shortcut(args.source)
    with open(args.source, "rb") as file:
        if file.read(len(MAGIC)) == MAGIC:
            raise SignError("%s is already signed. To change it, write an editable copy first: "
                            "inspect_shortcut.py FILE --extract COPY" % args.source.name)
    check_lint(plist, args.target, args.min_os, args.allow_errors)
    output = args.output or default_output(args.source)
    check_output(args.source, output, args.force)
    name = installed_name(output)
    data = plistlib.dumps(plist, fmt=plistlib.FMT_BINARY)

    signed, how, rename = None, "by this Mac", ""
    accepted = args.accept_upload
    use_mac = args.backend == "native" or args.backend == "auto" and sys.platform == "darwin"
    if use_mac and sys.platform != "darwin":
        raise SignError("Apple's signing tool only exists on a Mac. Use --backend hosted here.")
    # The code of the web service means that this Mac could not sign and the person agreed to the service.
    if use_mac and (args.backend == "native" or accepted != approval_code(args.server, data)):
        code = approval_code("this Mac, " + args.mode, data)
        if accepted != code:
            ask_first(plist, name, len(data), None, code, accepted)
            return 3
        accepted = None
        try:
            signed = native_sign(data, args.mode, name)
        except MacNotReady as exc:
            if args.backend == "native":
                raise
            print("%s A web service can sign it instead." % exc)
    if signed is None:
        host = check_server(args.server)
        if args.mode != "anyone":
            raise SignError("Only a Mac can sign for people who know you. Use --mode anyone for the web service.")
        if len(data) > MAX_UPLOAD:
            raise SignError("This shortcut is too large for the web service (%d MB at most)." % (MAX_UPLOAD >> 20))
        code = approval_code(args.server, data)
        if accepted != code:
            ask_first(plist, name, len(data), host, code, accepted)
            return 3
        try:
            signed = hosted_sign(args.server, host, data)
        except SignError as exc:
            if args.server != SERVER:
                raise
            raise SignError("%s\nThe same service also signs in any browser, on a computer or on the iPhone:\n"
                            "  open %s, choose %s,\n  and save the signed file as %s"
                            % (exc, WEB_PAGE, args.source, output.name)) from None
        how = "by %s%s" % (host, check_result(plist, signed, args.allow_unverified))
        rename = ' The service calls it "input" there, so rename it afterwards.'

    save(output, signed, args.force)
    print('Signed %s.\n\nFile: %s\n  On the iPhone it is called "%s", like the file.' % (how, output, name))
    link = icloud_link(signed)
    if link:
        picture = output.with_name(name + ".qr.png")
        save(picture, qr_png(link), force=True)
        print("Link: %s\n  Opened on the iPhone, it installs the shortcut too.%s" % (link, rename))
        print("QR code: %s\n  The same link for the camera of the iPhone, to scan from a computer's screen." % picture)
        print("\nApple keeps the copy behind this link on iCloud. Anyone with the file or the link can read all of it.")
    return 0


# ------------------------------------------------------- before signing ----

def check_lint(plist, target, min_os, allow_errors):
    for platform in ("ios", "macos") if target == "both" else (target,):
        errors = [error for error in validate(plist, platform, min_os).by("error")
                  if not allow_errors or error["code"] in ("E_ROOT", "E_NO_ACTIONS", "E_BAD_ACTION")]
        if errors:
            raise SignError("Fix these lint errors first:\n%s\nIf this shortcut already works on an iPhone, add --allow-errors."
                            % "\n".join("  [%s] %s" % (error["code"], error["message"]) for error in errors))


def default_output(source):
    """Say Hello.unsigned.shortcut -> Say Hello.shortcut, since the file name becomes the shortcut's name."""
    output = source.with_name(installed_name(source) + ".shortcut")
    return source.parent / "signed" / output.name if output == source else output


def check_output(source, output, force):
    """Find out before the upload, not after it, when the signed file could not be saved."""
    if output.exists() and output.samefile(source):
        raise SignError("The signed file would replace the original: they are the same file.")
    if output.exists() and not force:
        raise SignError("%s already exists. Choose another name with -o, or replace it with --force." % output)
    folder = output.parent
    while not folder.exists():
        folder = folder.parent
    try:
        with tempfile.TemporaryFile(dir=str(folder)):
            pass
    except OSError as exc:
        raise SignError("The signed file cannot be saved in %s (%s)." % (folder, exc.strerror)) from None


def check_server(url):
    """The host name of the service. Plain http is only for a service on this computer or network."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    try:
        local = ipaddress.ip_address(host).is_private
    except ValueError:
        local = host == "localhost"
    if not host or parts.scheme != "https" and not (parts.scheme == "http" and local):
        raise SignError("The signing service needs an https address, not %s" % url)
    return host


def approval_code(server, data):
    """Ties the person's yes to this exact shortcut and this service."""
    return hashlib.sha256(server.encode() + b"\n" + data).hexdigest()[:8]


def ask_first(plist, name, size, host, code, previous):
    """Show what would go online, and where. No host means that Apple's own tool signs."""
    actions = plist["WFWorkflowActions"]
    count = len(actions)
    signer = "a web service" if host else "Apple"
    print("Nothing was uploaded yet: %s has to sign this shortcut, and the person must agree first.\n" % signer)
    if previous:
        print("  The code %s does not match: the shortcut or the service changed since it was shown.\n" % previous)
    print("  Shortcut: %s (%d action%s, %.1f KB)" % (name, count, "" if count == 1 else "s", size / 1024))
    print("  Goes to:  %s, which receives everything in it" % (host or "Apple, through the signing tool of this Mac"))
    print("  Stays at: Apple's iCloud, where anyone with the signed file or its link can read it")
    found = find_private_data(plist)
    if found:
        print("  Looks private (shortened here, sent in full):")
        lines = list(dict.fromkeys("%s: %s %s" % (
            "Settings" if item.action is None else name_of(actions[item.action].get("WFWorkflowActionIdentifier")), item.kind, item.shown)
            for item in found))
        for line in lines[:20]:
            print("    - " + line)
        if len(lines) > 20:
            print("    - and %d more" % (len(lines) - 20))
        print('  None of it has to be sent: a "text" step with an "importQuestion" lets the iPhone ask for it while installing.')
    else:
        print("  No phone numbers, emails, contacts, places, passwords or keys were recognized in it.")
    print("\nShow this to the person. When they agree, run the same command again with:\n  --accept-upload %s" % code)


# -------------------------------------------------------------- signing ----

def native_sign(data, mode, name):
    """Sign with Apple's own tool. Raises MacNotReady when the Mac has no tool or no iCloud sign-in."""
    tool = shutil.which("shortcuts")
    if not tool:
        raise MacNotReady("This Mac has no shortcuts command (it needs macOS 12 or newer).")
    with tempfile.TemporaryDirectory() as folder:
        source, output = Path(folder, name + ".shortcut"), Path(folder, "signed", name + ".shortcut")
        output.parent.mkdir()
        source.write_bytes(data)
        try:
            done = subprocess.run([tool, "sign", "--mode", mode, "--input", str(source), "--output", str(output)],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            raise SignError("Apple's signing tool did not finish in %d seconds." % TIMEOUT) from None
        said = done.stdout.decode("utf-8", "replace").strip()
        if SIGN_IN.search(said) and not output.exists():
            raise MacNotReady("This Mac is not signed in to iCloud, which Apple's signing tool needs.")
        if done.returncode or not output.exists():
            raise SignError("Apple's signing tool failed: %s" % shorten(said))
        return output.read_bytes()


class NoRedirect(HTTPRedirectHandler):
    """The approval names one service, so the upload never follows a redirect to another."""

    def redirect_request(self, *args):
        return None


def hosted_sign(server, host, data):
    request = Request(server, data=data, headers={"Content-Type": "application/octet-stream",
                                                  "Accept": "application/octet-stream",
                                                  "User-Agent": "shortcut-signer/2.0"})
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with build_opener(NoRedirect()).open(request, timeout=TIMEOUT) as answer:
                signed = answer.read(MAX_DOWNLOAD + 1)
                checksum = answer.headers.get("X-Shortcut-Signed-SHA256")
            break
        except HTTPError as exc:
            with exc:
                if exc.code in RETRY_ON and attempt < ATTEMPTS:
                    wait = exc.headers.get("Retry-After", "")
                    time.sleep(min(int(wait), 30) if wait.isdecimal() else 2 * attempt)
                    continue
                said = service_error(exc)
                if "unsupported_minimum_client_version" in said:
                    said += '\nTo have the service lower that version, use --server "%s?compatibility=true"' % server
                raise SignError("%s answered: %s" % (host, said)) from None
        except (URLError, HTTPException, OSError) as exc:
            raise SignError("This computer could not reach %s (%s)." % (host, getattr(exc, "reason", exc))) from None
    if not signed.startswith(MAGIC):
        raise SignError("%s sent back something that is not a signed shortcut." % host)
    if len(signed) > MAX_DOWNLOAD or checksum and checksum.lower() != hashlib.sha256(signed).hexdigest():
        raise SignError("The signed file was damaged on the way back. Try again.")
    return signed


def service_error(exc):
    """The service's own explanation, for example: Needs a newer version. (code, HTTP 422)"""
    try:
        error = json.loads(exc.read(65536))["error"]
        return "%s (%s, HTTP %d)" % (shorten(str(error["message"])), shorten(str(error["code"])), exc.code)
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        return "HTTP %d %s" % (exc.code, exc.reason)


def shorten(text):
    return re.sub(r"\s+", " ", text)[:300]


# -------------------------------------------------------- after signing ----

def check_result(sent, signed, allow_unverified):
    """Open the signed file and make sure that it still holds the shortcut that was sent."""
    try:
        received = read_signed_plist(signed)
    except SignedFileError as exc:
        if allow_unverified:
            return ". It could not be compared with the original, so look through it on the iPhone before running it"
        raise SignError("The signed file could not be opened to compare it with the original: %s "
                        "To keep it anyway, add --allow-unverified." % exc) from None
    if all((sent.get(key) or None) == (received.get(key) or None) for key in BEHAVIOUR):
        return " and checked: it holds exactly the actions that were sent"
    if not has_old_format(sent) or action_names(sent) != action_names(received):
        raise SignError("The service sent back a different shortcut, so it was thrown away.")
    if not allow_unverified:
        raise SignError("This shortcut has the old format from before iOS 13. Apple updates it while signing, so it came back "
                        "changed, with the same actions in the same order. To keep it, add --allow-unverified.")
    return ". Apple updated its old format, so compare both files with inspect_shortcut.py before running it"


def action_names(plist):
    return [action.get("WFWorkflowActionIdentifier") for action in plist.get("WFWorkflowActions") or [] if isinstance(action, dict)]


def save(path, data, force):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb" if force else "xb") as file:
            file.write(data)
    except OSError as exc:
        raise SignError("The signed file could not be saved as %s (%s)." % (path, exc.strerror)) from None


if __name__ == "__main__":
    sys.exit(main())
