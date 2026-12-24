"""A saved check of one draft."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from .checking import Citation

CHARACTERS_PER_UNIT = 20_000


class Status(StrEnum):
    WORKING = "working"
    READY = "ready"
    FAILED = "failed"


class AiStatus(StrEnum):
    NONE = "none"
    WORKING = "working"
    READY = "ready"
    FAILED = "failed"


@dataclass(frozen=True)
class Check:
    id: UUID
    title: str
    status: Status
    error: str | None
    ai_status: AiStatus
    ai_run: int
    ai_error: str | None
    sources: int
    verdicts: Mapping[str, int]
    created_by: str
    created_at: datetime


@dataclass(frozen=True)
class Material:
    """What a person sends: the draft and the text of each source by its citation key."""

    draft: str
    sources: Mapping[str, str]

    @property
    def units(self) -> int:
        """What it counts against the plan."""
        return 1 + (len(self.draft) + sum(map(len, self.sources.values()))) // CHARACTERS_PER_UNIT


@dataclass(frozen=True)
class Placed:
    """A citation and its place in the draft."""

    position: int
    citation: Citation
