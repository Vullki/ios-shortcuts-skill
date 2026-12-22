"""icloud.py — read a shortcut from its iCloud link, which is how people share one from an iPhone.

Behind https://www.icloud.com/shortcuts/<id> Apple keeps a readable copy for anyone who has the link.
"""
from __future__ import annotations

from http.client import HTTPException
import json
import plistlib
import re
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from xml.parsers.expat import ExpatError

RECORDS = "https://www.icloud.com/shortcuts/api/records/"
LINK = re.compile(r"https?://(?:www\.)?icloud\.com/shortcuts/(?:api/records/)?([0-9a-f]{32})\b", re.IGNORECASE)
MAX_SIZE = 64 * 1024 * 1024
TIMEOUT = 60


class LinkError(ValueError):
    """The link does not lead to a shortcut that can be read; the message says why."""


def read_link(link):
    """The shortcut behind an iCloud link, with the name it is shared under."""
    match = LINK.match(link)
    if not match:
        raise LinkError("it is not an iCloud link to a shortcut (https://www.icloud.com/shortcuts/ and 32 letters and digits). "
                        "From any other page, download the .shortcut file and use that.")
    try:
        fields = json.loads(_get(RECORDS + match.group(1).lower()))["fields"]
        plist = plistlib.loads(_get(fields["shortcut"]["value"]["downloadURL"].replace("${f}", "shortcut")))
        return {**plist, "WFWorkflowName": fields["name"]["value"]}
    except HTTPError as exc:
        exc.close()
        if exc.code == 404:
            raise LinkError("there is no shortcut behind this link. It was deleted, or the link is not complete.") from None
        raise LinkError("iCloud answered HTTP %d." % exc.code) from None
    except (OSError, HTTPException) as exc:
        raise LinkError("this computer could not reach iCloud (%s). Use the .shortcut file instead."
                        % getattr(exc, "reason", exc)) from None
    except LinkError:
        raise
    except (ValueError, KeyError, TypeError, ExpatError):
        raise LinkError("iCloud's answer could not be read. Use the .shortcut file instead.") from None


def _get(url):
    with urlopen(Request(url, headers={"User-Agent": "shortcut-reader/2.0"}), timeout=TIMEOUT) as answer:
        data = answer.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise LinkError("the shortcut is too large (more than %d MB)." % (MAX_SIZE >> 20))
    return data
