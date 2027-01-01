import hashlib

import pytest
import requests
import responses

from tender_agent import portal
from tender_agent.portal import BASE_URL, PortalClient, PortalError

FILE_URL = f"{BASE_URL}/p/attachment/A1/file"


class FakeTime:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def clock(self) -> float:
        return self.now


@pytest.fixture
def fake_time():
    return FakeTime()


@pytest.fixture
def client(fake_time):
    return PortalClient(sleep=fake_time.sleep, clock=fake_time.clock)


@responses.activate
def test_download_is_named_after_its_hash(client, tmp_path):
    responses.get(FILE_URL, body=b"%PDF-1.7")
    file = client.download("A1", tmp_path)
    assert file.sha256 == hashlib.sha256(b"%PDF-1.7").hexdigest()
    assert file.path.read_bytes() == b"%PDF-1.7"
    assert file.size == 8


@responses.activate
def test_server_errors_are_retried(client, fake_time, tmp_path):
    responses.get(FILE_URL, status=503)
    responses.get(FILE_URL, body=requests.ConnectionError())
    responses.get(FILE_URL, body=b"ok")
    assert client.download("A1", tmp_path).size == 2
    assert fake_time.sleeps == [20.0, 40.0]


@responses.activate
def test_gives_up_after_three_attempts(client, tmp_path):
    responses.get(FILE_URL, body=requests.Timeout())
    with pytest.raises(PortalError, match="3 attempts"):
        client.download("A1", tmp_path)
    assert len(responses.calls) == 3


@responses.activate
def test_retry_after_is_respected(client, fake_time, tmp_path):
    responses.get(FILE_URL, status=429, headers={"Retry-After": "15"})
    responses.get(FILE_URL, body=b"ok")
    client.download("A1", tmp_path)
    assert fake_time.sleeps == [15.0]


@responses.activate
@pytest.mark.parametrize("status", [302, 404])
def test_redirects_and_client_errors_are_not_retried(client, tmp_path, status):
    responses.get(FILE_URL, status=status, headers={"Location": "https://example.com/"})
    with pytest.raises(PortalError, match=str(status)):
        client.download("A1", tmp_path)
    assert len(responses.calls) == 1


@responses.activate
def test_requests_are_spaced(client, fake_time, tmp_path):
    responses.get(FILE_URL, body=b"ok")
    client.download("A1", tmp_path)
    client.download("A1", tmp_path)
    assert fake_time.sleeps == [10.0]


@responses.activate
def test_large_files_are_refused(client, tmp_path, monkeypatch):
    monkeypatch.setattr(portal, "MAX_FILE_SIZE", 3)
    responses.get(FILE_URL, body=b"four")
    with pytest.raises(PortalError, match="larger"):
        client.download("A1", tmp_path)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("bad", ["../secret", "", "a b"])
def test_unsafe_identifiers_are_refused(client, tmp_path, bad):
    with pytest.raises(ValueError):
        client.download(bad, tmp_path)
    with pytest.raises(ValueError):
        client.tender(bad)


@responses.activate
def test_search_targets_the_it_category(client):
    responses.get(f"{BASE_URL}/search/", body="<p>0 תוצאות</p>")
    assert client.search(page=2).total == 0
    sent = responses.calls[0].request.params
    assert sent["q"] == ":updateDate:category:ZD17"
    assert sent["page"] == "2"
