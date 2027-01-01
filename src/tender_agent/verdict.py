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
