"""Saving drafts with their sources, scanning them in the background, and reading the results."""

from __future__ import annotations

from collections.abc import Mapping
from unicodedata import normalize
from uuid import UUID

from foundation.domain.errors import InvalidInput, LimitReached, NotFound
from foundation.domain.plans import PLANS
from products.citation_checker.domain.checking import Verdict
from products.citation_checker.domain.checks import CHARACTERS_PER_UNIT, Check, Material, Placed, Status

from .judging import start_judging
from .ports import CheckUnits, Scanner

SCAN_JOB = "citation_checker.scan"
NOT_FOUND = "There is no such check."


class Checks:
    def __init__(self, units: CheckUnits, scanner: Scanner):
        self._units, self._scanner = units, scanner

    async def add(
        self, org_id: UUID, title: str, draft: str, sources: Mapping[str, str], ai: bool, actor: str
    ) -> Check:
        if not draft.strip():
            raise InvalidInput("Add the text of your draft first.")
        # A Mac writes the "ü" of a file name as two characters, and the draft usually has one.
        texts = {normalize("NFC", key): normalize("NFC", text) for key, text in sources.items()}
        material = Material(normalize("NFC", draft), texts)
        async with self._units(org_id) as unit:
            await unit.store.lock_storage()
            limit = PLANS[await unit.store.plan()].storage_items
            if await unit.store.units() + material.units > limit:
                size = limit * CHARACTERS_PER_UNIT // 1_000_000
                raise LimitReached(
                    f"Your plan keeps up to {limit:,} checks or {size:,} million characters. "
                    "Delete a check or upgrade."
                )
            check_id = await unit.store.add(title.strip() or "Untitled draft", material, ai, actor)
            await unit.jobs.add(SCAN_JOB, {"check_id": str(check_id)}, org_id)
        return await self.get(org_id, check_id)

    async def scan(self, org_id: UUID, check_id: UUID) -> None:
        async with self._units(org_id) as unit:
            check = await unit.store.get(check_id)
            if check is None or check.status is not Status.WORKING:
                return
            material = await unit.store.material(check_id)
        try:
            citations = await self._scanner.scan(material)
        except InvalidInput as e:
            await self._fail(org_id, check_id, e.message)
            return
        async with self._units(org_id) as unit:
            if await unit.store.save_scan(check_id, citations) and await unit.store.wants_ai(check_id):
                await start_judging(unit, org_id, check_id)

    async def give_up(self, org_id: UUID, check_id: UUID) -> None:
        await self._fail(org_id, check_id, "The app failed while reading this draft.")

    async def get(self, org_id: UUID, check_id: UUID) -> Check:
        async with self._units(org_id) as unit:
            check = await unit.store.get(check_id)
        if check is None:
            raise NotFound(NOT_FOUND)
        return check

    async def material(self, org_id: UUID, check_id: UUID) -> Material:
        await self.get(org_id, check_id)
        async with self._units(org_id) as unit:
            return await unit.store.material(check_id)

    async def citations(
        self, org_id: UUID, check_id: UUID, verdict: Verdict | None, after: int, limit: int
    ) -> list[Placed]:
        await self.get(org_id, check_id)
        async with self._units(org_id) as unit:
            return await unit.store.citations(check_id, verdict, after, limit)

    async def page(self, org_id: UUID, before: UUID | None, limit: int) -> list[Check]:
        async with self._units(org_id) as unit:
            return await unit.store.page(before, limit)

    async def delete(self, org_id: UUID, check_id: UUID) -> None:
        async with self._units(org_id) as unit:
            if not await unit.store.delete(check_id):
                raise NotFound(NOT_FOUND)

    async def _fail(self, org_id: UUID, check_id: UUID, error: str) -> None:
        async with self._units(org_id) as unit:
            await unit.store.save_failure(check_id, error)


