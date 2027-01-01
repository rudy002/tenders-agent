from datetime import datetime

import pytest

from tender_agent.portal_pages import ISRAEL, PortalFormatError, parse_search, parse_tender

CARD = """
<div class="result-container">
  <a href="/ilgstorefront/he/p/4000000001">
    <h2 class="search-results-content-head">מערכת מידע</h2>
  </a>
  <span class="status font-weight-normal">פורסם</span>
  <span class="last-date">מועד אחרון להגשה:</span>
  <span class="font-weight-normal number last-date">{deadline}</span>
</div>"""


def document(id: str, kind: str, date: str) -> str:
    link = f'<a class="download-link" data-name="{id}"><p>{{}}</p></a>'
    return f"""
<div class="winning-bidder-wrapper">
  <div class="document-date">{link.format(date)}</div>
  <div class="document-head">{link.format(kind)}</div>
  <div class="attachment-description">{link.format("file " + id)}</div>
</div>"""


def tender_page(documents: str = "") -> str:
    return f"""
<div class="bids-h-wrapper"><h1>מכרז פומבי</h1><h2>מערכת מידע</h2></div>
<div class="details-head"><h3>שם המפרסם:</h3><h2> משרד  הפנים </h2></div>
<div class="bid-num"><h3>מס' פרסום:</h3><span>4000000001</span></div>
<span id="status-output">פורסם</span>
<span id="lastDate">24/02/2027 ,13:00</span>
{documents}"""


def test_search_page():
    page = parse_search("<p>1,824 תוצאות</p>" + CARD.format(deadline="03/02/2027 14:00"))
    assert page.total == 1824
    assert page.tenders[0].number == "4000000001"
    assert page.tenders[0].title == "מערכת מידע"
    assert page.tenders[0].deadline == datetime(2027, 2, 3, 14, 0, tzinfo=ISRAEL)


def test_search_deadline_can_be_empty():
    page = parse_search("<p>1 תוצאות</p>" + CARD.format(deadline=""))
    assert page.tenders[0].deadline is None


@pytest.mark.parametrize("html", ["<p>new design</p>", "<p>12 תוצאות</p>"])
def test_changed_search_page_is_an_error(html):
    with pytest.raises(PortalFormatError):
        parse_search(html)


def test_search_without_results():
    assert parse_search("<p>0 תוצאות</p>").tenders == ()


def test_tender_page_removes_duplicate_documents():
    booklet = document("A1", "חוברת המכרז", "31/12/2026 13:40")
    tender = parse_tender(tender_page(booklet + booklet), "4000000001")
    assert tender.publisher == "משרד הפנים"
    assert tender.deadline == datetime(2027, 2, 24, 13, 0, tzinfo=ISRAEL)
    assert [item.id for item in tender.documents] == ["A1"]
    assert tender.documents[0].description == "file A1"


def test_latest_booklet():
    html = tender_page(
        document("OLD", "חוברת המכרז", "13/08/2025 10:43")
        + document("NEW", "חוברת המכרז", "26/03/2026 16:47")
        + document("QA", "מענה לשאלות הבהרה", "27/03/2026 10:00")
    )
    booklet = parse_tender(html, "4000000001").latest_booklet()
    assert booklet is not None
    assert booklet.id == "NEW"


def test_no_booklet():
    assert parse_tender(tender_page(), "4000000001").latest_booklet() is None


def test_unknown_tender_is_an_error():
    with pytest.raises(PortalFormatError, match="not found"):
        parse_tender("<html><p>home page</p></html>", "4000000001")


def test_document_outside_the_known_layout_is_an_error():
    with pytest.raises(PortalFormatError, match="documents"):
        parse_tender(tender_page('<a class="download-link" data-name="A1"></a>'), "4000000001")


def test_control_characters_are_removed_from_text():
    html = tender_page().replace("מערכת מידע", "מערכת\x1b]0;x\x07 \u202eמידע\x9b2J")
    assert parse_tender(html, "4000000001").title == "מערכת]0;x מידע2J"
