"""Connects the parts of the citation checker and hands them to the service."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from foundation.infrastructure.jobs import Job
from foundation.services import ProductModule, Services

from .api.routes import build_router
from .api.schemas import ExampleOut
from .application.checks import SCAN_JOB, Checks
from .application.judging import JUDGE_JOB, PRODUCT, Judging
from .infrastructure.scanner import ChildProcessScanner
from .infrastructure.store import PostgresCheckUnits

DATA = Path(__file__).parent / "data"


def load_example() -> ExampleOut:
    sources = {p.stem: p.read_text(encoding="utf-8") for p in sorted((DATA / "sources").glob("*.txt"))}
    draft = (DATA / "example-draft.md").read_text(encoding="utf-8")
    return ExampleOut(title="Example: napping and memory", draft=draft, sources=sources)


def create(services: Services) -> ProductModule:
    units = PostgresCheckUnits(services.database)
    checks, judging = Checks(units, ChildProcessScanner()), Judging(units, services.model)

    async def scan(job: Job) -> None:
        await checks.scan(*_target(job))

    async def scan_failed(job: Job) -> None:
        await checks.give_up(*_target(job))

    async def judge(job: Job) -> None:
        await judging.judge(*_target(job), job.payload["run"], job.payload["position"])

    async def judge_failed(job: Job) -> None:
        await judging.give_up(*_target(job), job.payload["run"])

    return ProductModule(
        slug=PRODUCT,
        name="Citation checker",
        summary="Check whether each source in your draft supports the sentence that cites it.",
        router=build_router(checks, judging, load_example()),
        jobs={SCAN_JOB: scan, JUDGE_JOB: judge},
        failed_jobs={SCAN_JOB: scan_failed, JUDGE_JOB: judge_failed},
    )


def _target(job: Job) -> tuple[UUID, UUID]:
    if job.org_id is None:
        raise ValueError(f"{job.kind} needs an organization")
    return job.org_id, UUID(job.payload["check_id"])
