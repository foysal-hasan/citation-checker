"""Request and response shapes."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from foundation.api.text import Text, no_null_bytes
from products.citation_checker.domain.checking import Verdict
from products.citation_checker.domain.checks import AiStatus, Placed, Status

MAX_DRAFT, MAX_SOURCE = 500_000, 5_000_000
NoNull = AfterValidator(no_null_bytes)
Key = Annotated[str, StringConstraints(min_length=1, max_length=200, strip_whitespace=True), NoNull]
SourceText = Annotated[str, StringConstraints(max_length=MAX_SOURCE), NoNull]


class CheckIn(BaseModel):
    title: Text = Field(default="", max_length=200)
    draft: Text = Field(min_length=1, max_length=MAX_DRAFT, description="Text with [@key] or [1] citations")
    sources: dict[Key, SourceText] = Field(max_length=300, description="Citation key to full source text")
    ai: bool = Field(default=False, description="Also let the AI judge each citation")


class CheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    status: Status
    error: str | None
    ai_status: AiStatus
    ai_error: str | None = Field(description="Why the AI stopped. Citations that it did not reach stay `not-judged`")
    sources: int
    verdicts: dict[str, int] = Field(description="How many citations have each verdict")
    created_by: str
    created_at: datetime


class MaterialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    draft: str
    sources: dict[str, str]


class ExampleOut(MaterialOut):
    title: str


class PassageOut(BaseModel):
    score: float
    text: str


class CitationOut(BaseModel):
    position: int
    claim: str
    key: str
    verdict: Verdict
    passages: list[PassageOut] = Field(description="Closest source passages by shared words; not proof of support")
    missing_numbers: list[str]
    quotes: list[str] = Field(description="AI quotes that were found in the source")
    rejected_quotes: list[str] = Field(description="AI quotes that are not in the source")
    explanation: str
    warnings: list[str]

    @classmethod
    def of(cls, placed: Placed) -> CitationOut:
        return cls(position=placed.position, **vars(placed.citation))
