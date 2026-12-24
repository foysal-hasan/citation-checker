"""HTTP routes. They translate between JSON and the use cases, and nothing else."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from foundation.api.dependencies import PrincipalDep
from products.citation_checker.application.checks import Checks
from products.citation_checker.application.judging import Judging
from products.citation_checker.domain.checking import Verdict

from .schemas import CheckIn, CheckOut, CitationOut, ExampleOut, MaterialOut

Limit = Annotated[int, Query(ge=1, le=100)]
Before = Annotated[UUID | None, Query(description="Return checks older than this id")]
After = Annotated[int, Query(ge=0, le=1_000_000, description="Return citations after this position")]


def build_router(checks: Checks, judging: Judging, example: ExampleOut) -> APIRouter:
    router = APIRouter(tags=["Citation checker"])

    @router.get("/example")
    async def get_example(_: PrincipalDep) -> ExampleOut:
        """An invented draft with invented sources, to try the product with."""
        return example

    @router.post("/checks", status_code=202)
    async def add_check(body: CheckIn, who: PrincipalDep) -> CheckOut:
        """Runs in the background. Read the check until neither `status` nor `ai_status` is `working`."""
        check = await checks.add(who.org_id, body.title, body.draft, body.sources, body.ai, who.actor)
        return CheckOut.model_validate(check)

    @router.get("/checks")
    async def list_checks(who: PrincipalDep, before: Before = None, limit: Limit = 50) -> list[CheckOut]:
        """The newest first, with the number of citations per verdict."""
        return [CheckOut.model_validate(c) for c in await checks.page(who.org_id, before, limit)]

    @router.get("/checks/{check_id}")
    async def get_check(check_id: UUID, who: PrincipalDep) -> CheckOut:
        """Its state, and how many citations have each verdict."""
        return CheckOut.model_validate(await checks.get(who.org_id, check_id))

    @router.get("/checks/{check_id}/material")
    async def get_material(check_id: UUID, who: PrincipalDep) -> MaterialOut:
        """The draft and sources as they were sent, for a check of a corrected draft."""
        return MaterialOut.model_validate(await checks.material(who.org_id, check_id))

    @router.get("/checks/{check_id}/citations")
    async def list_citations(
        check_id: UUID, who: PrincipalDep, verdict: Verdict | None = None, after: After = 0, limit: Limit = 50
    ) -> list[CitationOut]:
        """In the order of the draft."""
        return [CitationOut.of(c) for c in await checks.citations(who.org_id, check_id, verdict, after, limit)]

    @router.post("/checks/{check_id}/judgements", status_code=202)
    async def judge(check_id: UUID, who: PrincipalDep) -> CheckOut:
        """The AI judges every citation that is `not-judged`. After a failure it goes on where it stopped."""
        return CheckOut.model_validate(await judging.start(who.org_id, check_id))

    @router.delete("/checks/{check_id}", status_code=204)
    async def delete_check(check_id: UUID, who: PrincipalDep) -> None:
        """Also deletes the draft, the sources and the results."""
        await checks.delete(who.org_id, check_id)

    return router
