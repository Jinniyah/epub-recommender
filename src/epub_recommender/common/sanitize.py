"""Makes untrusted HTML (book blurbs, Libib text, AI output) safe to show (ADR-008)."""
import html

import nh3

TAGS = {"p", "br", "b", "strong", "i", "em", "ul", "ol", "li"}


def safe_html(text: str) -> str:
    """Keep simple formatting only: no links, images, styles, scripts or attributes of any kind."""
    return nh3.clean(text, tags=TAGS, attributes={})


def plain_text(text: str) -> str:
    """The words only, on one line."""
    return " ".join(html.unescape(nh3.clean(text.replace("<", " <"), tags=set())).split())
