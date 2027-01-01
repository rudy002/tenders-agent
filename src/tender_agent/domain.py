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
