"""Read PDF files page by page."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

MIN_LETTERS = 20
SCAN_COVERAGE = 0.5

# Direction marks, zero-width characters, soft hyphen and pdfium's line-break marker.
_INVISIBLE = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\ufffe]")


class UnsupportedDocument(Exception):
    """The file is not a PDF that can be opened."""


class PageState(StrEnum):
    READABLE = "readable"
    BLANK = "blank"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class Page:
    number: int
    raw: str
    text: str
    state: PageState


def read_pdf(path: Path) -> list[Page]:
    try:
        document = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as error:
        raise UnsupportedDocument(f"{path.name}: {error}") from error
    with document:
        return [_read_page(document[index], index + 1) for index in range(len(document))]


def clean_text(raw: str) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", raw))
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def page_state(text: str, image_coverage: float) -> PageState:
    if sum(character.isalpha() for character in text) >= MIN_LETTERS:
        return PageState.READABLE
    if image_coverage >= SCAN_COVERAGE:
        return PageState.UNREADABLE
    return PageState.READABLE if text else PageState.BLANK


def _read_page(page: pdfium.PdfPage, number: int) -> Page:
    raw = page.get_textpage().get_text_range()
    text = clean_text(raw)
    return Page(number, raw, text, page_state(text, _image_coverage(page)))


def _image_coverage(page: pdfium.PdfPage) -> float:
    """Share of the page covered by its largest image."""
    width, height = page.get_size()
    largest = 0.0
    for image in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE]):
        left, bottom, right, top = image.get_bounds()
        largest = max(largest, (right - left) * (top - bottom))
    return float(largest / (width * height))
