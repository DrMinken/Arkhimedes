"""Find version-specific links in Wildcard's official ASA server changelog."""

import re
import urllib.request
from html.parser import HTMLParser
from typing import Optional
from urllib.parse import quote

TOPIC = "https://survivetheark.com/index.php?/forums/topic/773786-asa-server-patch-notes/"
VERSION_HEADING = re.compile(r"^v([0-9]+(?:\.[0-9]+)+)(?=$|\s|[-–—])", re.IGNORECASE)
BLOCKS = {"p", "h2", "h3", "h4", "h5", "h6"}
MAX_PAGE = 2_000_000
MAX_HEADING = 160


def heading_version(heading: str) -> Optional[str]:
    if len(heading) > MAX_HEADING:
        return None
    match = VERSION_HEADING.match(heading)
    if not match or (re.search(r"\bclients?\b", heading, re.I) and not re.search(r"\bservers?\b", heading, re.I)):
        return None
    return match[1]


class _Headings(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.versions: dict[str, str] = {}
        self._depth = 0
        self._block = ""
        self._heading = False
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "div" and (self._depth or dict(attrs).get("data-role") == "commentContent"):
            self._depth += 1
        if not self._depth:
            return
        if tag in BLOCKS:
            self._block, self._heading, self._text = tag, tag != "p", []
        elif tag in ("strong", "b") and self._block == "p" and not "".join(self._text).strip():
            self._heading = True
        elif tag == "br" and self._block:
            self._text.append(" ")

    def handle_data(self, data: str) -> None:
        if self._block:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == self._block:
            heading = " ".join("".join(self._text).split())
            version = heading_version(heading) if self._heading else None
            if version:
                self.versions.setdefault(version, heading)
            self._block = ""
        if tag == "div" and self._depth:
            self._depth -= 1
            if not self._depth:
                self._block = ""


def fetch_heading(version: str) -> Optional[str]:
    req = urllib.request.Request(TOPIC, headers={"User-Agent": "Arkhimedes"})
    with urllib.request.urlopen(req, timeout=10) as response:
        page = response.read(MAX_PAGE + 1)
    if len(page) > MAX_PAGE:
        raise ValueError("official patch notes page is too large")
    parser = _Headings()
    parser.feed(page.decode("utf-8", errors="replace"))
    parser.close()
    return parser.versions.get(version)


def link(version: object, heading: object) -> Optional[str]:
    if isinstance(version, str) and isinstance(heading, str) and heading_version(heading) == version:
        return TOPIC + "#:~:text=" + quote(heading, safe="").replace("-", "%2D")
    return None
