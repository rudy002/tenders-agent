"""Check that a quote really appears on the page it claims to come from."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from tender_agent.documents import Page

MIN_LENGTH = 12


def quote_is_on_page(quote: str, page_number: int, pages: Sequence[Page]) -> bool:
    wanted = _key(quote)
    if len(wanted) < MIN_LENGTH:
        return False
    pattern = re.escape(wanted)
    # "5 years" must not be found inside "15 years" or "1.5 years".
    if wanted[0].isdigit():
        pattern = r"(?<!\d)(?<!\d[.,/:])" + pattern
    if wanted[-1].isdigit():
        pattern += r"(?!\d)(?![.,/:]\d)"
    return any(page.number == page_number and re.search(pattern, _key(page.text)) for page in pages)


def _key(text: str) -> str:
    """Drop spaces and punctuation, which PDF extraction moves around, except inside numbers."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[\W_]+", _separator, normalized)


def _separator(match: re.Match[str]) -> str:
    before = match.string[max(match.start() - 1, 0) : match.start()]
    after = match.string[match.end() : match.end() + 1]
    if not (before.isdigit() and after.isdigit()):
        return ""
    return match.group() if match.group() in {".", ",", "/", ":"} else " "
