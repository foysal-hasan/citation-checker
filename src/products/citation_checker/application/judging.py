"""Asking the AI about one citation per job, so that a long draft does not hold a worker."""

from __future__ import annotations

import asyncio
from uuid import UUID

from foundation.application.ports import LanguageModel
from foundation.domain.errors import Conflict, LimitReached, NotFound, Unavailable
from products.citation_checker.domain.checking import INSTRUCTIONS, Judgement, Verdict, build_prompt, verify
from products.citation_checker.domain.checks import AiStatus, Check, Placed

from .ports import CheckUnit, CheckUnits

PRODUCT = "citation-checker"
JUDGE_JOB = "citation_checker.judge"
MAX_JUDGED = 100


async def start_judging(unit: CheckUnit, org_id: UUID, check_id: UUID) -> None:
    """Begins with the first citation that is not judged, so a stopped run goes on where it was."""
    run = await unit.store.start_ai(check_id)
    if run is None:
        raise Conflict("The AI is at work on this check, has finished it, or the draft is not read yet.")
    waiting = await unit.store.citations(check_id, Verdict.NOT_JUDGED, 0, MAX_JUDGED + 1)
    if len(waiting) > MAX_JUDGED:
        error = f"The AI judges up to {MAX_JUDGED} citations in one check. Split this draft into smaller parts."
        await unit.store.finish_ai(check_id, run, error)
    elif waiting:
        await _add_job(unit, org_id, check_id, run, waiting[0])
    else:
        await unit.store.finish_ai(check_id, run)


async def _add_job(unit: CheckUnit, org_id: UUID, check_id: UUID, run: int, citation: Placed) -> None:
    payload = {"check_id": str(check_id), "run": run, "position": citation.position}
    await unit.jobs.add(JUDGE_JOB, payload, org_id)


class Judging:
    def __init__(self, units: CheckUnits, model: LanguageModel):
        self._units, self._model = units, model

    async def start(self, org_id: UUID, check_id: UUID) -> Check:
        async with self._units(org_id) as unit:
            if await unit.store.get(check_id) is None:
                raise NotFound("There is no such check.")
            await start_judging(unit, org_id, check_id)
            check = await unit.store.get(check_id)
        if check is None:
            raise NotFound("There is no such check.")
        return check

    async def judge(self, org_id: UUID, check_id: UUID, run: int, position: int) -> None:
        async with self._units(org_id) as unit:
            check, placed = await unit.store.get(check_id), await unit.store.citation(check_id, position)
            if check is None or check.ai_status is not AiStatus.WORKING or check.ai_run != run:
                return
            if placed is None or placed.citation.verdict is not Verdict.NOT_JUDGED:
                return
            plan, source = await unit.store.plan(), await unit.store.source(check_id, placed.citation.key)
        prompt, notes = await asyncio.to_thread(build_prompt, placed.citation, source)
        try:
            judgement = await self._model.structured(
                org_id=org_id, plan=plan, product=PRODUCT, system=INSTRUCTIONS, prompt=prompt, schema=Judgement
            )
        except (LimitReached, Unavailable) as e:
            await self._stop(org_id, check_id, run, e.message)
            return
        judged = await asyncio.to_thread(verify, placed.citation, judgement, source)
        judged.warnings.extend(notes)
        async with self._units(org_id) as unit:
            if not await unit.store.save_judgement(check_id, run, Placed(position, judged)):
                return
            if following := await unit.store.citations(check_id, Verdict.NOT_JUDGED, position, 1):
                await _add_job(unit, org_id, check_id, run, following[0])
            else:
                await unit.store.finish_ai(check_id, run)

    async def give_up(self, org_id: UUID, check_id: UUID, run: int) -> None:
        await self._stop(org_id, check_id, run, "The app failed while judging a citation.")

    async def _stop(self, org_id: UUID, check_id: UUID, run: int, error: str) -> None:
        async with self._units(org_id) as unit:
            await unit.store.finish_ai(check_id, run, error)
