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
