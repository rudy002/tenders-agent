import pypdfium2 as pdfium

from tender_agent.cli import main
from tender_agent.portal import DownloadedFile, PortalError
from tender_agent.portal_pages import BOOKLET, SearchPage, Tender, TenderDocument, TenderSummary


class FakeClient:
    def __init__(self, documents=(), error=None):
        self.documents = documents
        self.error = error

    def search(self, page):
        return SearchPage(1, (TenderSummary("42", "Cloud system", "open", None),))

    def tender(self, number):
        if self.error:
            raise self.error
        return Tender(number, "Cloud system", "Ministry", "open", None, tuple(self.documents))

    def download(self, document_id, folder):
        path = folder / document_id
        if document_id == "PDF":
            document = pdfium.PdfDocument.new()
            document.new_page(200, 200)
            document.save(path)
        else:
            path.write_bytes(b"not a pdf")
        return DownloadedFile(path, "0" * 64, path.stat().st_size)


def test_search(capsys):
    assert main(["search"], FakeClient()) == 0
    assert "42" in capsys.readouterr().out


def test_fetch_reports_page_states(capsys, tmp_path):
    client = FakeClient([TenderDocument("PDF", BOOKLET, "main", None)])
    assert main(["fetch", "42", "--folder", str(tmp_path)], client) == 0
    assert "1 blank" in capsys.readouterr().out


def test_fetch_reports_unsupported_files(capsys, tmp_path):
    client = FakeClient([TenderDocument("DOCX", BOOKLET, "main", None)])
    assert main(["fetch", "42", "--folder", str(tmp_path)], client) == 0
    assert "unsupported format" in capsys.readouterr().out


def test_fetch_without_booklet(capsys, tmp_path):
    assert main(["fetch", "42", "--folder", str(tmp_path)], FakeClient()) == 0
    assert "checked by hand" in capsys.readouterr().out


def test_portal_errors_are_readable(capsys):
    assert main(["fetch", "42"], FakeClient(error=PortalError("HTTP 404"))) == 1
    assert "HTTP 404" in capsys.readouterr().err
