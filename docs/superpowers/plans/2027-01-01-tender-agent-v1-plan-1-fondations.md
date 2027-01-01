# tender-agent V1, plan 1 : fondations

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** télécharger un vrai appel d'offres, lire ses PDF page par page, vérifier une citation et calculer un verdict, sans LLM ni base de données.

**Architecture:** des modules indépendants, testés sans réseau. L'analyse du HTML est séparée du client HTTP, et le verdict est une fonction pure. Une commande `tender-agent` relie la collecte et la lecture.

**Tech Stack:** Python 3.14, uv, pydantic, requests, BeautifulSoup, pypdfium2, pytest, ruff, mypy.

Spécification : `docs/superpowers/specs/2027-01-01-tender-agent-v1-design.md`

## Feuille de route de la V1

La V1 est découpée en quatre plans. Chacun donne un résultat utilisable. Les plans 2 à 4 seront détaillés
au moment de les commencer, car ils dépendent de ce que le précédent aura mesuré.

| Plan | Contenu | Terminé quand | Étapes de la spec |
|---|---|---|---|
| **1. Fondations** (ce document) | verdict, portail, lecture des PDF, citations | `tender-agent fetch` lit un vrai dossier | 1, 2 |
| **2. Extraction** | module `llm`, arbre de conditions, outil d'annotation, 10 dossiers annotés | rappel et coût mesurés sur 10 dossiers | 3 |
| **3. Agent et reprise** | profils, vérification, commande `check`, PostgreSQL, Docker, collecte `sync` limitée aux horaires du portail, serveur MCP | un dossier analysé depuis un client MCP, reprise après arrêt | 4, 5 |
| **4. Évaluation finale** | 20 dossiers réservés, comparaison avec un seul prompt, README | scores publiés dans le README | 6 |

### À trancher au début du plan 2

- Compte API et budget de mise au point. Le plan 1 ne coûte rien.
- Format de sortie du modèle : l'arbre de conditions est récursif, il faudra vérifier que les sorties
  structurées l'acceptent, sinon utiliser une liste plate avec un identifiant de parent.
- Une « réponse aux questions » peut être un dossier complet révisé (89 pages dans 4000605833). Il faudra
  décider quel document fait foi.
- Choix des 30 dossiers : écarter les fiches de test (בדיקה), les annulées, et le matériel pur.

## Global Constraints

- Python `>=3.14`, dépendances gérées par `uv`, `uv.lock` commité.
- Code, messages affichés et commits en anglais.
- Au plus une requête toutes les 10 secondes vers le portail, sans parallélisme, avec un User-Agent qui nomme le projet.
- Seules les adresses du domaine `mr.gov.il` sont acceptées. Taille maximale : 30 Mo par fichier.
- 3 essais espacés pour les timeouts, les erreurs 5xx et 429. Aucun nouvel essai pour les autres erreurs 4xx.
- Délais : 30 s pour une page, 60 s pour un PDF.
- Aucun test n'utilise le réseau. Aucun PDF du portail dans le dépôt.
- Page du portail non reconnue : erreur explicite, jamais une liste vide silencieuse.

## Faits vérifiés le 2027-01-01

- La catégorie informatique porte le code `ZD17` ; la pagination se fait avec `page=0`, `page=1`, etc.
- Le portail répond `200` même pour un numéro inexistant : il faut contrôler le numéro affiché.
- Chaque document apparaît plusieurs fois dans la page (versions mobile et bureau).
- `pypdfium2` garde les mots hébreux entiers là où `pypdf` les coupe (`מציעאשר`, `ל הגשת`), et il est plus rapide.
- Le code de ce plan a été exécuté dans un prototype temporaire : 69 tests passent, et la commande `fetch`
  a fonctionné sur trois vrais dossiers.

## Fichiers

| Fichier | Rôle |
|---|---|
| `src/tender_agent/domain.py` | conditions, citations, statuts |
| `src/tender_agent/verdict.py` | calcul du verdict |
| `src/tender_agent/portal_pages.py` | HTML du portail vers objets Python |
| `src/tender_agent/portal.py` | requêtes, délais, retries, téléchargement |
| `src/tender_agent/documents.py` | PDF vers pages de texte nettoyé |
| `src/tender_agent/quotes.py` | contrôle des citations |
| `src/tender_agent/cli.py` | commandes `search` et `fetch` |

---

### Tâche 1 : Outils, conditions et verdict

**Fichiers :**
- Modifier : `.gitignore`, `pyproject.toml`, `uv.lock`
- Créer : `src/tender_agent/domain.py`, `src/tender_agent/verdict.py`
- Créer : `.github/workflows/ci.yml`
- Test : `tests/test_verdict.py`

**Interfaces :**
- Utilise : rien.
- Fournit : `Status`, `Verdict`, `Kind`, `Quote`, `Condition`, `Group`, `iter_conditions(node)` ; `evaluate(node, statuses) -> Status | None` ; `decide(root, statuses, *, has_unreadable_pages) -> Decision(verdict, reasons)`.

- [x] **Étape 1 : Créer la branche**

```bash
git switch -c feat/v1-foundations
```

- [x] **Étape 2 : Protéger les secrets et les données locales**

```bash
cat >> .gitignore <<'EOF'

# Secrets and local data
.env
data/
.DS_Store
EOF
```

- [x] **Étape 3 : Installer et configurer les outils**

```bash
uv add pydantic
uv add --dev pytest ruff mypy
```

```bash
cat >> pyproject.toml <<'EOF'

[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.mypy]
strict = true
files = ["src"]

[[tool.mypy.overrides]]
module = ["pypdfium2.*"]
ignore_missing_imports = true

[tool.pytest.ini_options]
testpaths = ["tests"]
EOF
```

- [x] **Étape 4 : Écrire les tests**

Contenu de `tests/test_verdict.py` :

```python
import pytest
from pydantic import ValidationError

from tender_agent.domain import Condition, Group, Kind, Quote, Status, Verdict
from tender_agent.verdict import decide, evaluate

MET, NOT_MET, UNKNOWN = Status.MET, Status.NOT_MET, Status.UNKNOWN


def condition(id: str, kind: Kind = Kind.COMPANY_FACT, verified: bool = True) -> Condition:
    quote = Quote(document_id="D1", page=1, text="quote", verified=verified)
    return Condition(id=id, text=id, kind=kind, quotes=[quote])


def group(rule: str, size: int, minimum: int | None = None) -> Group:
    children = [condition(str(index)) for index in range(size)]
    return Group(rule=rule, minimum=minimum, children=children)


def numbered(*statuses: Status) -> dict[str, Status]:
    return {str(index): status for index, status in enumerate(statuses)}


@pytest.mark.parametrize(
    ("rule", "minimum", "statuses", "expected"),
    [
        ("all", None, (MET, MET), MET),
        ("all", None, (MET, UNKNOWN), UNKNOWN),
        ("all", None, (UNKNOWN, NOT_MET), NOT_MET),
        ("any", None, (NOT_MET, MET), MET),
        ("any", None, (NOT_MET, UNKNOWN), UNKNOWN),
        ("any", None, (NOT_MET, NOT_MET), NOT_MET),
        ("at_least", 2, (MET, MET, NOT_MET), MET),
        ("at_least", 2, (MET, UNKNOWN, NOT_MET), UNKNOWN),
        ("at_least", 2, (UNKNOWN, NOT_MET, NOT_MET), NOT_MET),
    ],
)
def test_group_rules(rule, minimum, statuses, expected):
    assert evaluate(group(rule, len(statuses), minimum), numbered(*statuses)) is expected


def test_nested_alternatives():
    alternatives = Group(rule="any", children=[condition("a"), condition("b")])
    root = Group(rule="all", children=[condition("c"), alternatives])
    statuses = {"a": NOT_MET, "b": MET, "c": MET}
    assert decide(root, statuses, has_unreadable_pages=False).verdict is Verdict.ELIGIBLE


def test_missing_status_is_unknown():
    assert evaluate(condition("a"), {}) is UNKNOWN


def test_action_is_ignored_when_everything_is_required():
    root = Group(rule="all", children=[condition("a"), condition("b", Kind.SUBMISSION_ACTION)])
    assert evaluate(root, {"a": MET}) is MET


def test_action_keeps_an_alternative_open():
    root = Group(rule="any", children=[condition("a"), condition("b", Kind.SUBMISSION_ACTION)])
    assert evaluate(root, {"a": NOT_MET}) is UNKNOWN


def test_not_met_gives_not_eligible_even_with_unreadable_pages():
    decision = decide(condition("a"), {"a": NOT_MET}, has_unreadable_pages=True)
    assert decision.verdict is Verdict.NOT_ELIGIBLE


@pytest.mark.parametrize(
    ("root", "unreadable"),
    [
        (None, False),
        (condition("a", Kind.SUBMISSION_ACTION), False),
        (condition("a"), True),
        (condition("a", verified=False), False),
        (Group(rule="any", children=[condition("a"), condition("b", verified=False)]), False),
    ],
)
def test_eligible_is_blocked(root, unreadable):
    decision = decide(root, {"a": MET, "b": MET}, has_unreadable_pages=unreadable)
    assert decision.verdict is Verdict.TO_CHECK
    assert decision.reasons


def test_duplicate_ids_are_rejected():
    root = Group(rule="all", children=[condition("a"), condition("a")])
    with pytest.raises(ValueError, match="unique"):
        decide(root, {"a": MET}, has_unreadable_pages=False)


@pytest.mark.parametrize(("rule", "minimum"), [("at_least", None), ("at_least", 3), ("all", 1)])
def test_invalid_minimum_is_rejected(rule, minimum):
    with pytest.raises(ValidationError):
        group(rule, 2, minimum)
```

- [x] **Étape 5 : Vérifier qu'ils échouent**

```bash
uv run pytest -q tests/test_verdict.py
```

Résultat attendu : échec avec `ModuleNotFoundError: No module named 'tender_agent.domain'`.

- [x] **Étape 6 : Écrire le code**

Contenu de `src/tender_agent/domain.py` :

```python
"""Shared vocabulary: eligibility conditions, their proof, and their status."""

from __future__ import annotations

from collections.abc import Iterator
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator


class Status(StrEnum):
    MET = "met"
    NOT_MET = "not_met"
    UNKNOWN = "unknown"


class Verdict(StrEnum):
    ELIGIBLE = "eligible"
    NOT_ELIGIBLE = "not_eligible"
    TO_CHECK = "to_check"


class Kind(StrEnum):
    COMPANY_FACT = "company_fact"
    SUBMISSION_ACTION = "submission_action"


class Quote(BaseModel):
    document_id: str
    page: int = Field(ge=1)
    text: str
    verified: bool = False


class Condition(BaseModel):
    type: Literal["condition"] = "condition"
    id: str
    text: str
    kind: Kind
    quotes: list[Quote] = Field(min_length=1)

    @property
    def is_proven(self) -> bool:
        return all(quote.verified for quote in self.quotes)


class Group(BaseModel):
    type: Literal["group"] = "group"
    rule: Literal["all", "any", "at_least"]
    minimum: int | None = None
    children: list[Node] = Field(min_length=1)

    @model_validator(mode="after")
    def check_minimum(self) -> Group:
        if self.rule == "at_least":
            if self.minimum is None or not 1 <= self.minimum <= len(self.children):
                raise ValueError("at_least needs a minimum between 1 and the number of children")
        elif self.minimum is not None:
            raise ValueError("minimum is only allowed with at_least")
        return self


Node = Annotated[Condition | Group, Field(discriminator="type")]
Group.model_rebuild()


def iter_conditions(node: Condition | Group) -> Iterator[Condition]:
    if isinstance(node, Condition):
        yield node
    else:
        for child in node.children:
            yield from iter_conditions(child)
```

Contenu de `src/tender_agent/verdict.py` :

```python
"""Turn condition statuses into a final verdict. Pure logic: no LLM, no network."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from tender_agent.domain import Condition, Group, Kind, Status, Verdict, iter_conditions


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reasons: tuple[str, ...] = ()


def evaluate(node: Condition | Group, statuses: Mapping[str, Status]) -> Status | None:
    """Return the status of a node, or None when it only holds submission actions."""
    if isinstance(node, Condition):
        if node.kind is Kind.SUBMISSION_ACTION:
            return None
        if not node.is_proven:
            return Status.UNKNOWN
        return statuses.get(node.id, Status.UNKNOWN)

    results = [evaluate(child, statuses) for child in node.children]
    if all(result is None for result in results):
        return None

    if node.rule == "all":
        needed = [result for result in results if result is not None]
        if Status.NOT_MET in needed:
            return Status.NOT_MET
        return Status.UNKNOWN if Status.UNKNOWN in needed else Status.MET

    # An action inside alternatives is a path the company could still take.
    minimum = 1 if node.minimum is None else node.minimum
    met = results.count(Status.MET)
    still_possible = len(results) - results.count(Status.NOT_MET)
    if met >= minimum:
        return Status.MET
    return Status.UNKNOWN if still_possible >= minimum else Status.NOT_MET


def decide(
    root: Condition | Group | None,
    statuses: Mapping[str, Status],
    *,
    has_unreadable_pages: bool,
) -> Decision:
    if root is None:
        return Decision(Verdict.TO_CHECK, ("no eligibility condition was found",))

    conditions = list(iter_conditions(root))
    if len({condition.id for condition in conditions}) != len(conditions):
        raise ValueError("condition ids must be unique")

    status = evaluate(root, statuses)
    if status is None:
        return Decision(Verdict.TO_CHECK, ("no condition about the company was found",))
    if status is Status.NOT_MET:
        return Decision(Verdict.NOT_ELIGIBLE)

    reasons = []
    if status is Status.UNKNOWN:
        reasons.append("at least one required condition is unknown")
    if has_unreadable_pages:
        reasons.append("some pages could not be read")
    if not all(condition.is_proven for condition in conditions):
        reasons.append("some quotes could not be verified")
    if reasons:
        return Decision(Verdict.TO_CHECK, tuple(reasons))
    return Decision(Verdict.ELIGIBLE)
```

Une démarche à faire (`submission_action`) est ignorée quand tout est exigé. Dans une alternative, elle compte
comme `unknown` : l'entreprise peut encore choisir cette voie, donc répondre « non éligible » serait faux.

- [x] **Étape 7 : Vérifier que tout passe**

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest -q
```

Résultat attendu : aucune erreur, `23 passed`.

- [x] **Étape 8 : Ajouter la CI**

Contenu de `.github/workflows/ci.yml` :

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v6
      - run: uv sync --locked
      - run: uv run ruff check .
      - run: uv run ruff format --check .
      - run: uv run mypy
      - run: uv run pytest
```

- [x] **Étape 9 : Commit**

```bash
git add -A
git commit -m "feat: compute eligibility verdicts from condition trees"
```


### Tâche 2 : Lire les pages du portail

**Fichiers :**
- Créer : `src/tender_agent/portal_pages.py`
- Test : `tests/test_portal_pages.py`

**Interfaces :**
- Utilise : rien.
- Fournit : `parse_search(html) -> SearchPage(total, tenders)` ; `parse_tender(html, number) -> Tender` ; `Tender.latest_booklet() -> TenderDocument | None` ; `TenderDocument(id, kind, description, published_at)` ; `PortalFormatError` ; constantes `BOOKLET`, `CLARIFICATIONS`.

- [x] **Étape 1 : Écrire les tests**

Contenu de `tests/test_portal_pages.py` :

```python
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
```

- [x] **Étape 2 : Vérifier qu'ils échouent**

```bash
uv run pytest -q tests/test_portal_pages.py
```

Résultat attendu : échec avec `ModuleNotFoundError: No module named 'tender_agent.portal_pages'`.

- [x] **Étape 3 : Écrire le code**

Contenu de `src/tender_agent/portal_pages.py` :

```python
"""Parse mr.gov.il pages. No network here: HTML in, typed objects out."""

from __future__ import annotations

import re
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
    return " ".join(tag.get_text(" ").split())


def _required(parent: Tag, selector: str) -> str:
    tag = parent.select_one(selector)
    if tag is None or not _text(tag):
        raise PortalFormatError(f"missing element: {selector}")
    return _text(tag)
```

- [x] **Étape 4 : Vérifier que tout passe**

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest -q
```

Résultat attendu : aucune erreur, `33 passed`.

- [x] **Étape 5 : Commit**

```bash
git add src tests
git commit -m "feat: parse tender search and detail pages"
```


### Tâche 3 : Client du portail

**Fichiers :**
- Modifier : `pyproject.toml`, `uv.lock`
- Créer : `src/tender_agent/portal.py`
- Test : `tests/test_portal.py`

**Interfaces :**
- Utilise : `parse_search`, `parse_tender`, `SearchPage`, `Tender` (tâche 2).
- Fournit : `PortalClient.search(page=0) -> SearchPage` ; `.tender(number) -> Tender` ; `.download(document_id, folder) -> DownloadedFile(path, sha256, size)` ; `PortalError`.

- [x] **Étape 1 : Installer les outils de test HTTP**

```bash
uv add --dev responses types-requests
```

- [x] **Étape 2 : Écrire les tests**

Contenu de `tests/test_portal.py` :

```python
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
    assert fake_time.sleeps == [2.0, 4.0]


@responses.activate
def test_gives_up_after_three_attempts(client, tmp_path):
    responses.get(FILE_URL, body=requests.Timeout())
    with pytest.raises(PortalError, match="3 attempts"):
        client.download("A1", tmp_path)
    assert len(responses.calls) == 3


@responses.activate
def test_retry_after_is_respected(client, fake_time, tmp_path):
    responses.get(FILE_URL, status=429, headers={"Retry-After": "7"})
    responses.get(FILE_URL, body=b"ok")
    client.download("A1", tmp_path)
    assert fake_time.sleeps == [7.0]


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
    assert fake_time.sleeps == [1.0]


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
```

- [x] **Étape 3 : Vérifier qu'ils échouent**

```bash
uv run pytest -q tests/test_portal.py
```

Résultat attendu : échec avec `ImportError: cannot import name 'portal' from 'tender_agent'`.

- [x] **Étape 4 : Écrire le code**

Contenu de `src/tender_agent/portal.py` :

```python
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
MIN_INTERVAL = 1.0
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
                wait = error.wait if error.wait is not None else 2.0**attempt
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
```

- [x] **Étape 5 : Vérifier que tout passe**

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest -q
```

Résultat attendu : aucune erreur, `45 passed`.

- [x] **Étape 6 : Commit**

```bash
git add pyproject.toml uv.lock src tests
git commit -m "feat: add a rate-limited portal client with retries"
```


### Tâche 4 : Lire les PDF page par page

**Fichiers :**
- Modifier : `pyproject.toml`, `uv.lock`
- Créer : `src/tender_agent/documents.py`
- Test : `tests/test_documents.py`

**Interfaces :**
- Utilise : rien.
- Fournit : `read_pdf(path) -> list[Page]` ; `Page(number, raw, text, state)` ; `PageState.READABLE | BLANK | UNREADABLE` ; `clean_text(raw) -> str` ; `UnsupportedDocument`.

- [x] **Étape 1 : Installer le lecteur de PDF**

```bash
uv add pypdfium2
```

- [x] **Étape 2 : Écrire les tests**

Contenu de `tests/test_documents.py` :

```python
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
```

- [x] **Étape 3 : Vérifier qu'ils échouent**

```bash
uv run pytest -q tests/test_documents.py
```

Résultat attendu : échec avec `ModuleNotFoundError: No module named 'tender_agent.documents'`.

- [x] **Étape 4 : Écrire le code**

Contenu de `src/tender_agent/documents.py` :

```python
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
```

Une page est illisible si elle a moins de 20 lettres et si une image couvre au moins la moitié de sa surface.
Un simple logo ne suffit donc pas à bloquer un dossier.

- [x] **Étape 5 : Vérifier que tout passe**

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest -q
```

Résultat attendu : aucune erreur, `56 passed`.

- [x] **Étape 6 : Commit**

```bash
git add pyproject.toml uv.lock src tests
git commit -m "feat: read pdf pages and detect scanned ones"
```


### Tâche 5 : Contrôler les citations

**Fichiers :**
- Créer : `src/tender_agent/quotes.py`
- Test : `tests/test_quotes.py`

**Interfaces :**
- Utilise : `Page`, `PageState` (tâche 4).
- Fournit : `quote_is_on_page(quote, page_number, pages) -> bool`, utilisé au plan 2 pour remplir `Quote.verified`.

- [x] **Étape 1 : Écrire les tests**

Contenu de `tests/test_quotes.py` :

```python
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
```

- [x] **Étape 2 : Vérifier qu'ils échouent**

```bash
uv run pytest -q tests/test_quotes.py
```

Résultat attendu : échec avec `ModuleNotFoundError: No module named 'tender_agent.quotes'`.

- [x] **Étape 3 : Écrire le code**

Contenu de `src/tender_agent/quotes.py` :

```python
"""Check that a quote really appears on the page it claims to come from."""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence

from tender_agent.documents import Page

MIN_LENGTH = 12


def quote_is_on_page(quote: str, page_number: int, pages: Sequence[Page]) -> bool:
    wanted = _key(quote)
    if len(wanted) < MIN_LENGTH:
        return False
    return any(page.number == page_number and wanted in _key(page.text) for page in pages)


def _key(text: str) -> str:
    """Keep letters and digits only: PDF extraction moves spaces and punctuation around."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return "".join(character for character in normalized if character.isalnum())
```

- [x] **Étape 4 : Vérifier que tout passe**

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest -q
```

Résultat attendu : aucune erreur, `64 passed`.

- [x] **Étape 5 : Commit**

```bash
git add src tests
git commit -m "feat: verify quotes against pdf pages"
```


### Tâche 6 : Commande `tender-agent`

**Fichiers :**
- Créer : `src/tender_agent/cli.py`
- Modifier : `src/tender_agent/__init__.py`, `pyproject.toml`
- Test : `tests/test_cli.py`

**Interfaces :**
- Utilise : `PortalClient`, `PortalError` (tâche 3), `BOOKLET`, `CLARIFICATIONS`, `PortalFormatError` (tâche 2), `read_pdf`, `UnsupportedDocument` (tâche 4).
- Fournit : `main(argv=None, client=None) -> int` ; commandes `tender-agent search` et `tender-agent fetch NUMBER`.

- [x] **Étape 1 : Écrire les tests**

Contenu de `tests/test_cli.py` :

```python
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
```

- [x] **Étape 2 : Vérifier qu'ils échouent**

```bash
uv run pytest -q tests/test_cli.py
```

Résultat attendu : échec avec `ModuleNotFoundError: No module named 'tender_agent.cli'`.

- [x] **Étape 3 : Écrire le code**

Contenu de `src/tender_agent/cli.py` :

```python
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
```

Relier la commande et retirer l'ancien message de démonstration :

```bash
sed -i '' 's/tender-agent = "tender_agent:main"/tender-agent = "tender_agent.cli:main"/' pyproject.toml
: > src/tender_agent/__init__.py
uv sync
```

- [x] **Étape 4 : Vérifier que tout passe**

```bash
uv run ruff format . && uv run ruff check . && uv run mypy && uv run pytest -q
```

Résultat attendu : aucune erreur, `69 passed`.

- [x] **Étape 5 : Essayer sur le vrai portail**

```bash
uv run tender-agent search
uv run tender-agent fetch 4000627531
uv run tender-agent fetch 9999999999
```

Résultat attendu : une liste de 20 fiches ; un dossier principal avec `58 readable` (sauf mise à jour depuis) ;
puis `Error: tender 9999999999: not found on the page`.

- [x] **Étape 6 : Commit**

```bash
git add src tests pyproject.toml uv.lock
git commit -m "feat: add search and fetch commands"
```


## Fin du plan 1

- [x] Les deux commandes fonctionnent sur le portail.
- [ ] Avec ton accord : pousser la branche, ouvrir la pull request et vérifier que la CI est verte.
- [ ] Écrire le plan 2.
