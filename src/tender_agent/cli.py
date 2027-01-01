"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from tender_agent.documents import UnsupportedDocument, read_pdf
from tender_agent.portal import PortalClient, PortalError
from tender_agent.portal_pages import CLARIFICATIONS, PortalFormatError


def main(argv: list[str] | None = None, client: PortalClient | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tender-agent")
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("search", help="list recent IT tenders")
    search.add_argument("--page", type=int, default=0)
    fetch = commands.add_parser("fetch", help="download a tender and check its pages")
    fetch.add_argument("number")
    fetch.add_argument("--folder", type=Path, default=Path("data/files"))
    arguments = parser.parse_args(argv)

    client = client or PortalClient()
    try:
        if arguments.command == "search":
            _search(client, arguments.page)
        else:
            _fetch(client, arguments.number, arguments.folder)
    except (PortalError, PortalFormatError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


def _search(client: PortalClient, page: int) -> None:
    result = client.search(page)
    print(f"{result.total} IT tenders")
    for tender in result.tenders:
        deadline = f"{tender.deadline:%Y-%m-%d}" if tender.deadline else "no date   "
        print(f"{tender.number}  {deadline}  {tender.status}  {tender.title}")


def _fetch(client: PortalClient, number: str, folder: Path) -> None:
    tender = client.tender(number)
    print(f"{tender.number}  {tender.title}\n{tender.publisher}")
    booklet = tender.latest_booklet()
    if booklet is None:
        print("No tender booklet: this tender has to be checked by hand.")
    wanted = [item for item in tender.documents if item == booklet or item.kind == CLARIFICATIONS]
    for document in wanted:
        file = client.download(document.id, folder)
        try:
            states = Counter(page.state.value for page in read_pdf(file.path))
            summary = ", ".join(f"{count} {state}" for state, count in sorted(states.items()))
        except UnsupportedDocument:
            summary = "unsupported format"
        print(f"- {document.kind} ({document.description}): {summary}  [{file.sha256[:12]}]")
