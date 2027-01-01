"""Check that a quote really appears on the page it claims to come from."""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence

from tender_agent.documents import Page

MIN_LENGTH = 12


def quote_is_on_page(quote: str, page_number: int, pages: Sequence[Page]) -> bool:
    wanted = _key(quote)
    if len(wanted) < MIN_LENGTH:
        return False
    return any(page.number == page_number and wanted in _key(page.text) for page in pages)


def _key(text: str) -> str:
    """Keep letters and digits only: PDF extraction moves spaces and punctuation around."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return "".join(character for character in normalized if character.isalnum())
