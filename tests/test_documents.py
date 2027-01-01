import pypdfium2 as pdfium
import pytest

from tender_agent.documents import PageState, UnsupportedDocument, clean_text, page_state, read_pdf

SENTENCE = "The bidder must have five years of experience"


def test_clean_text_removes_invisible_characters_and_extra_spaces():
    assert clean_text("\u200fתנאי   סף\u200e\r\n\r\n  מקצועיים ") == "תנאי סף\nמקצועיים"


def test_clean_text_normalizes_hebrew_presentation_forms():
    assert clean_text("\ufb2aלום") == clean_text("ש\u05c1לום")


@pytest.mark.parametrize(
    ("text", "coverage", "expected"),
    [
        (SENTENCE, 0.0, PageState.READABLE),
        (SENTENCE, 1.0, PageState.READABLE),
        ("35", 0.05, PageState.READABLE),
        ("35", 0.9, PageState.UNREADABLE),
        ("", 0.9, PageState.UNREADABLE),
        ("", 0.0, PageState.BLANK),
    ],
)
def test_page_state(text, coverage, expected):
    assert page_state(text, coverage) is expected


def test_read_pdf_keeps_page_numbers(tmp_path):
    path = tmp_path / "blank.pdf"
    document = pdfium.PdfDocument.new()
    document.new_page(200, 200)
    document.new_page(200, 200)
    document.save(path)
    pages = read_pdf(path)
    assert [(page.number, page.state) for page in pages] == [
        (1, PageState.BLANK),
        (2, PageState.BLANK),
    ]


def test_scanned_page_is_unreadable(tmp_path):
    path = tmp_path / "scan.pdf"
    document = pdfium.PdfDocument.new()
    page = document.new_page(200, 200)
    image = pdfium.PdfImage.new(document)
    image.set_bitmap(pdfium.PdfBitmap.new_native(10, 10, pdfium.raw.FPDFBitmap_BGR))
    image.set_matrix(pdfium.PdfMatrix().scale(200, 200))
    page.insert_obj(image)
    page.gen_content()
    document.save(path)
    assert read_pdf(path)[0].state is PageState.UNREADABLE


def test_other_files_are_unsupported(tmp_path):
    path = tmp_path / "file.docx"
    path.write_bytes(b"PK not a pdf")
    with pytest.raises(UnsupportedDocument):
        read_pdf(path)
