import pytest

from tender_agent.documents import Page, PageState
from tender_agent.quotes import quote_is_on_page

# Real defects seen in the portal's PDFs: split words, moved punctuation, glued numbers.
TEXT = ".4.3.1.1ניסיון המציע בייעוץ הנדסי )יש לעמוד באחד\nמהתנאים החלופיים( . 4.2תנאי ס ף מנהליים :"
PAGES = [
    Page(number=5, raw="", text="Something else entirely", state=PageState.READABLE),
    Page(number=6, raw="", text=TEXT, state=PageState.READABLE),
]


@pytest.mark.parametrize(
    "quote",
    [
        "ניסיון המציע בייעוץ הנדסי (יש לעמוד באחד מהתנאים החלופיים)",
        "תנאי סף מנהליים:",
    ],
)
def test_quote_is_found_despite_extraction_defects(quote):
    assert quote_is_on_page(quote, 6, PAGES)


def test_wrong_page():
    assert not quote_is_on_page("תנאי סף מנהליים", 5, PAGES)
    assert not quote_is_on_page("תנאי סף מנהליים", 99, PAGES)


def test_invented_quote():
    assert not quote_is_on_page("ניסיון המציע בפיתוח תוכנה", 6, PAGES)


def test_changed_number_is_not_accepted():
    pages = [Page(1, "", "ניסיון של 7 שנים לפחות", PageState.READABLE)]
    assert quote_is_on_page("ניסיון של 7 שנים לפחות", 1, pages)
    assert not quote_is_on_page("ניסיון של 5 שנים לפחות", 1, pages)


@pytest.mark.parametrize("quote", ["", "...", "תנאי סף"])
def test_short_quotes_prove_nothing(quote):
    assert not quote_is_on_page(quote, 6, PAGES)
