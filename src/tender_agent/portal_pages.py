"""Parse mr.gov.il pages. No network here: HTML in, typed objects out."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, Tag

ISRAEL = ZoneInfo("Asia/Jerusalem")
BOOKLET = "חוברת המכרז"
CLARIFICATIONS = "מענה לשאלות הבהרה"


class PortalFormatError(Exception):
    """The page does not look like what we expect: fail loudly, never return nothing."""


@dataclass(frozen=True)
class TenderSummary:
    number: str
    title: str
    status: str
    deadline: datetime | None


@dataclass(frozen=True)
class SearchPage:
    total: int
    tenders: tuple[TenderSummary, ...]


@dataclass(frozen=True)
class TenderDocument:
    id: str
    kind: str
    description: str
    published_at: datetime | None


@dataclass(frozen=True)
class Tender:
    number: str
    title: str
    publisher: str
    status: str
    deadline: datetime | None
    documents: tuple[TenderDocument, ...]

    def latest_booklet(self) -> TenderDocument | None:
        booklets = [document for document in self.documents if document.kind == BOOKLET]
        oldest = datetime.min.replace(tzinfo=ISRAEL)
        return max(booklets, key=lambda item: item.published_at or oldest, default=None)


def parse_search(html: str) -> SearchPage:
    soup = BeautifulSoup(html, "html.parser")
    found = re.search(r"([\d,]+)\s*תוצאות", soup.get_text(" "))
    if found is None:
        raise PortalFormatError("search page: result count not found")
    total = int(found.group(1).replace(",", ""))
    cards = soup.select("div.result-container")
    if total and not cards:
        raise PortalFormatError(f"search page: {total} results announced but none found")
    return SearchPage(total, tuple(_parse_card(card) for card in cards))


def parse_tender(html: str, number: str) -> Tender:
    soup = BeautifulSoup(html, "html.parser")
    # The portal answers 200 for unknown tenders, so the number itself must be checked.
    shown = soup.select_one(".bid-num span")
    if shown is None or _text(shown) != number:
        raise PortalFormatError(f"tender {number}: not found on the page")
    deadline = soup.select_one("#lastDate")
    return Tender(
        number=number,
        title=_required(soup, ".bids-h-wrapper h2"),
        publisher=_required(soup, ".details-head h2"),
        status=_required(soup, "#status-output"),
        deadline=_parse_date(_text(deadline)) if deadline else None,
        documents=_parse_documents(soup),
    )


def _parse_card(card: Tag) -> TenderSummary:
    link = card.select_one('a[href*="/he/p/"]')
    number = re.search(r"/he/p/(\d+)$", str(link["href"])) if link else None
    if number is None:
        raise PortalFormatError("search page: result without a tender number")
    deadline = card.select_one("span.number.last-date")
    return TenderSummary(
        number=number.group(1),
        title=_required(card, "h2.search-results-content-head"),
        status=_required(card, "span.status"),
        deadline=_parse_date(_text(deadline)) if deadline else None,
    )


def _parse_documents(soup: BeautifulSoup) -> tuple[TenderDocument, ...]:
    documents: dict[str, TenderDocument] = {}
    # Each document appears several times (mobile and desktop layouts).
    for box in soup.select("div.winning-bidder-wrapper"):
        link = box.select_one("a.download-link[data-name]")
        if link is None:
            continue
        id = str(link["data-name"])
        description = box.select_one(".attachment-description")
        published = box.select_one(".document-date")
        documents.setdefault(
            id,
            TenderDocument(
                id=id,
                kind=_required(box, ".document-head"),
                description=_text(description) if description else "",
                published_at=_parse_date(_text(published)) if published else None,
            ),
        )
    linked = {str(link["data-name"]) for link in soup.select("a.download-link[data-name]")}
    if linked != documents.keys():
        raise PortalFormatError("tender page: some documents could not be parsed")
    return tuple(documents.values())


def _parse_date(text: str) -> datetime | None:
    found = re.search(r"(\d{2}/\d{2}/\d{4})(?:[\s,]+(\d{2}:\d{2}))?", text)
    if found is None:
        return None
    # Without a time, a deadline runs until the end of the day.
    value = f"{found.group(1)} {found.group(2) or '23:59'}"
    return datetime.strptime(value, "%d/%m/%Y %H:%M").replace(tzinfo=ISRAEL)


def _text(tag: Tag) -> str:
    text = " ".join(tag.get_text(" ").split())
    # Control and direction characters could alter the terminal this text is printed to.
    return "".join(item for item in text if unicodedata.category(item) not in {"Cc", "Cf"})


def _required(parent: Tag, selector: str) -> str:
    tag = parent.select_one(selector)
    if tag is None or not _text(tag):
        raise PortalFormatError(f"missing element: {selector}")
    return _text(tag)
