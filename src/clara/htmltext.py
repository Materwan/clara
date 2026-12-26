"""What the two HTML-to-text converters (web pages in `connectors/web.py`, mail in `connectors/mail.py`) share: which
elements hold no text to read, and where a `<head>` ends."""

from __future__ import annotations

from html.parser import HTMLParser

# the only elements a head may hold: any other one starts the body, whether `</head>` and `<body>` are written or not
_IN_HEAD = frozenset({"base", "link", "meta", "title", "style", "script", "noscript", "template"})
BLOCKS = frozenset(
    {"p", "div", "section", "article", "header", "footer", "li", "ul", "ol", "table", "tr", "pre", "blockquote"}
    | {f"h{level}" for level in range(1, 7)}
)
# no void element here: it has no end tag, so it would skip everything after it
SKIPPED = frozenset({"script", "style", "noscript", "svg", "template"})


class SkippingParser(HTMLParser):
    """An HTMLParser that knows when it is inside something that is not read. A converter calls `enter` for each start tag
    and `leave` for each end tag, then asks `skipping`."""

    SKIP: frozenset[str] = SKIPPED

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.in_head = False

    def enter(self, tag: str) -> None:
        if tag in self.SKIP:
            self.skip += 1
        elif not self.skip:
            self.in_head = tag == "head" or (self.in_head and tag in _IN_HEAD)

    def leave(self, tag: str) -> None:
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag == "head" and not self.skip:
            self.in_head = False

    @property
    def skipping(self) -> bool:
        return self.skip > 0 or self.in_head

    def end_head_at(self, data: str) -> None:
        """Text that is not blank, outside any element of the head, starts the body too."""
        if not self.skip and data.strip():
            self.in_head = False
