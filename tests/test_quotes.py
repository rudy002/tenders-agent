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


@pytest.mark.parametrize(
    ("page_text", "quote"),
    [
        ("15 years of experience", "5 years of experience"),
        ("a budget of at least 1000", "a budget of at least 100"),
        ("a minimum ratio of 1.5", "a minimum ratio of 15"),
        ("a minimum ratio of 1.5", "a minimum ratio of 1"),
        ("1.5 years of experience", "5 years of experience"),
        ("between 1 and 5 projects, 1 5 in total", "between 1 and 5 projects, 15 in total"),
    ],
)
def test_part_of_a_number_is_not_accepted(page_text, quote):
    pages = [Page(1, "", page_text, PageState.READABLE)]
    assert quote_is_on_page(page_text, 1, pages)
    assert not quote_is_on_page(quote, 1, pages)


def test_number_followed_by_the_next_clause():
    pages = [Page(1, "", "ניסיון לפי חלופה :1\n.4.3.2 המציע", PageState.READABLE)]
    assert quote_is_on_page("ניסיון לפי חלופה 1", 1, pages)


@pytest.mark.parametrize("quote", ["", "...", "תנאי סף"])
def test_short_quotes_prove_nothing(quote):
    assert not quote_is_on_page(quote, 6, PAGES)
