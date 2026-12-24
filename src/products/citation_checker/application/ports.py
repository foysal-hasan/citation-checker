"""What the checks need: storage, where each unit of work belongs to one organization, and a scanner."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol
from uuid import UUID

from foundation.application.ports import JobQueue
from products.citation_checker.domain.checking import Verdict
from products.citation_checker.domain.checks import Check, Material, Placed


class CheckStore(Protocol):
    async def plan(self) -> str: ...
    async def lock_storage(self) -> None: ...
    async def units(self) -> int: ...
    async def add(self, title: str, material: Material, ai: bool, actor: str) -> UUID: ...
    async def get(self, check_id: UUID) -> Check | None: ...
    async def material(self, check_id: UUID) -> Material: ...
    async def source(self, check_id: UUID, key: str) -> str: ...
    async def page(self, before: UUID | None, limit: int) -> list[Check]: ...
    async def delete(self, check_id: UUID) -> bool: ...

    async def save_scan(self, check_id: UUID, citations: Sequence[dict[str, Any]]) -> bool:
        """Only while the check is being scanned."""

    async def save_failure(self, check_id: UUID, error: str) -> bool:
        """Only while the check is being scanned."""

    async def wants_ai(self, check_id: UUID) -> bool: ...

    async def citations(
        self, check_id: UUID, verdict: Verdict | None, after: int, limit: int
    ) -> list[Placed]: ...
    async def citation(self, check_id: UUID, position: int) -> Placed | None: ...

    async def start_ai(self, check_id: UUID) -> int | None:
        """The new run number, or None if the AI is at work or the check is not ready."""

    async def save_judgement(self, check_id: UUID, run: int, judged: Placed) -> bool:
        """Only in the current run, and only for a citation that nobody has judged."""

    async def finish_ai(self, check_id: UUID, run: int, error: str | None = None) -> bool:
        """Only if this run is still the current one."""


class CheckUnit(Protocol):
    @property
    def store(self) -> CheckStore: ...
    @property
    def jobs(self) -> JobQueue: ...


class CheckUnits(Protocol):
    def __call__(self, org_id: UUID) -> AbstractAsyncContextManager[CheckUnit]: ...


class Scanner(Protocol):
    async def scan(self, material: Material) -> list[dict[str, Any]]:
        """Raises InvalidInput if the draft has no citations or is too large to compare."""
