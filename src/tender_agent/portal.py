"""Polite HTTP client for mr.gov.il."""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests

from tender_agent.portal_pages import SearchPage, Tender, parse_search, parse_tender

BASE_URL = "https://mr.gov.il/ilgstorefront/he"
USER_AGENT = "Mozilla/5.0 (tender-agent portfolio project)"
IT_CATEGORY = "ZD17"
ATTEMPTS = 3
# Requested by https://mr.gov.il/ilgstorefront/robots.txt (Crawl-delay: 10).
MIN_INTERVAL = 10.0
MAX_WAIT = 60.0
MAX_FILE_SIZE = 30 * 1024 * 1024


class PortalError(Exception):
    """The portal could not give a usable answer."""


class _Retryable(Exception):
    def __init__(self, message: str, wait: float | None = None) -> None:
        super().__init__(message)
        self.wait = wait


@dataclass(frozen=True)
class DownloadedFile:
    path: Path
    sha256: str
    size: int


class PortalClient:
    def __init__(
        self,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._session = session or requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    def search(self, page: int = 0) -> SearchPage:
        params = {
            "q": f":updateDate:category:{IT_CATEGORY}",
            "text": "",
            "s": "TENDER",
            "page": str(page),
        }
        return parse_search(self._get(f"{BASE_URL}/search/", params, timeout=30).decode("utf-8"))

    def tender(self, number: str) -> Tender:
        if not re.fullmatch(r"\d{1,20}", number):
            raise ValueError("a tender number only contains digits")
        return parse_tender(self._get(f"{BASE_URL}/p/{number}", timeout=30).decode("utf-8"), number)

    def download(self, document_id: str, folder: Path) -> DownloadedFile:
        if not re.fullmatch(r"[0-9A-F]{1,64}", document_id):
            raise ValueError("invalid document id")
        content = self._get(f"{BASE_URL}/p/attachment/{document_id}/file", timeout=60)
        sha256 = hashlib.sha256(content).hexdigest()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / sha256
        path.write_bytes(content)
        return DownloadedFile(path, sha256, len(content))

    def _get(self, url: str, params: dict[str, str] | None = None, *, timeout: float) -> bytes:
        for attempt in range(1, ATTEMPTS + 1):
            self._respect_rate_limit()
            try:
                return self._get_once(url, params, timeout)
            except _Retryable as error:
                if attempt == ATTEMPTS:
                    raise PortalError(f"{url}: {error} after {ATTEMPTS} attempts") from error
                wait = error.wait if error.wait is not None else MIN_INTERVAL * 2**attempt
                self._sleep(min(wait, MAX_WAIT))
        raise AssertionError("unreachable")

    def _get_once(self, url: str, params: dict[str, str] | None, timeout: float) -> bytes:
        try:
            # Redirects are refused so that a request can never leave the portal.
            with self._session.get(
                url, params=params, timeout=timeout, stream=True, allow_redirects=False
            ) as response:
                if response.status_code == 429 or response.status_code >= 500:
                    retry_after = response.headers.get("Retry-After", "")
                    wait = float(retry_after) if retry_after.isdigit() else None
                    raise _Retryable(f"HTTP {response.status_code}", wait)
                if response.status_code != 200:
                    raise PortalError(f"{url}: HTTP {response.status_code}")
                content = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    content += chunk
                    if len(content) > MAX_FILE_SIZE:
                        raise PortalError(f"{url}: file larger than {MAX_FILE_SIZE} bytes")
                return bytes(content)
        except (
            requests.Timeout,
            requests.ConnectionError,
            requests.exceptions.ChunkedEncodingError,
        ) as error:
            raise _Retryable(type(error).__name__) from error

    def _respect_rate_limit(self) -> None:
        if self._last_request is not None:
            remaining = MIN_INTERVAL - (self._clock() - self._last_request)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request = self._clock()
