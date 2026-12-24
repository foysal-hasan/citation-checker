"""Checks in Postgres. Row-level security limits every query to one organization, and every query names it."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from foundation.infrastructure.database import Database, Row
from foundation.infrastructure.jobs import PostgresJobs
from foundation.infrastructure.organization_store import OrganizationStore
from products.citation_checker.domain.checking import Citation, Verdict
from products.citation_checker.domain.checks import AiStatus, Check, Material, Placed, Status

CHECK = """c.id, c.title, c.status, c.error, c.ai_status, c.ai_run, c.ai_error, c.created_by, c.created_at,
    (SELECT count(*) FROM citation_checker_sources s WHERE s.org_id = c.org_id AND s.check_id = c.id) AS sources,
    (SELECT coalesce(jsonb_object_agg(verdict, n), '{}') FROM (
        SELECT verdict, count(*) AS n FROM citation_checker_citations r
        WHERE r.org_id = c.org_id AND r.check_id = c.id GROUP BY verdict) v) AS verdicts"""
CITATION = "claim, key, verdict, passages, missing_numbers, quotes, rejected_quotes, explanation, warnings"


class PostgresChecks(OrganizationStore):
    async def lock_storage(self) -> None:
        await self._one("SELECT pg_advisory_xact_lock(hashtextextended('citation_checker:' || %(org)s::text, 0))")

    async def units(self) -> int:
        row = await self._one(
            "SELECT coalesce(sum(units), 0)::bigint AS n FROM citation_checker_checks WHERE org_id = %(org)s"
        )
        return row["n"] if row else 0

    async def add(self, title: str, material: Material, ai: bool, actor: str) -> UUID:
        row = await self._one(
            """INSERT INTO citation_checker_checks (org_id, title, draft, units, wants_ai, created_by)
               VALUES (%(org)s, %(title)s, %(draft)s, %(units)s, %(ai)s, %(actor)s) RETURNING id""",
            title=title, draft=material.draft, units=material.units, ai=ai, actor=actor,
        )
        assert row is not None  # noqa: S101
        async with self._db.cursor() as cursor:
            await cursor.executemany(
                "INSERT INTO citation_checker_sources (org_id, check_id, key, body) VALUES (%s, %s, %s, %s)",
                [(self._org, row["id"], key, text) for key, text in material.sources.items()],
            )
        return row["id"]

    async def get(self, check_id: UUID) -> Check | None:
        row = await self._one(
            f"SELECT {CHECK} FROM citation_checker_checks c WHERE c.org_id = %(org)s AND c.id = %(id)s",  # noqa: S608
            id=check_id,
        )
        return _check(row) if row else None

    async def material(self, check_id: UUID) -> Material:
        row = await self._one(
            "SELECT draft FROM citation_checker_checks WHERE org_id = %(org)s AND id = %(id)s", id=check_id
        )
        sources = await self._all(
            "SELECT key, body FROM citation_checker_sources WHERE org_id = %(org)s AND check_id = %(id)s ORDER BY key",
            id=check_id,
        )
        return Material(row["draft"] if row else "", {s["key"]: s["body"] for s in sources})

    async def source(self, check_id: UUID, key: str) -> str:
        row = await self._one(
            """SELECT body FROM citation_checker_sources
               WHERE org_id = %(org)s AND check_id = %(id)s AND key = %(key)s""",
            id=check_id, key=key,
        )
        return row["body"] if row else ""

    async def page(self, before: UUID | None, limit: int) -> list[Check]:
        older = " AND c.id < %(before)s" if before else ""
        rows = await self._all(
            f"""SELECT {CHECK} FROM citation_checker_checks c WHERE c.org_id = %(org)s{older}
                ORDER BY c.id DESC LIMIT %(limit)s""",  # noqa: S608
            before=before, limit=limit,
        )
        return [_check(r) for r in rows]

    async def delete(self, check_id: UUID) -> bool:
        return await self._changed(
            "DELETE FROM citation_checker_checks WHERE org_id = %(org)s AND id = %(id)s", id=check_id
        )

    async def save_scan(self, check_id: UUID, citations: Sequence[dict[str, Any]]) -> bool:
        saved = await self._changed(
            """UPDATE citation_checker_checks SET status = 'ready'
               WHERE org_id = %(org)s AND id = %(id)s AND status = 'working'""",
            id=check_id,
        )
        if saved:
            async with self._db.cursor() as cursor:
                await cursor.executemany(
                    """INSERT INTO citation_checker_citations
                         (org_id, check_id, position, claim, key, verdict, passages, missing_numbers, warnings)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    [
                        (self._org, check_id, position, c["claim"], c["key"], c["verdict"], Jsonb(c["passages"]),
                         c["missing_numbers"], c["warnings"])
                        for position, c in enumerate(citations, 1)
                    ],
                )
        return saved

    async def save_failure(self, check_id: UUID, error: str) -> bool:
        return await self._changed(
            """UPDATE citation_checker_checks SET status = 'failed', error = %(error)s
               WHERE org_id = %(org)s AND id = %(id)s AND status = 'working'""",
            id=check_id, error=error,
        )

    async def wants_ai(self, check_id: UUID) -> bool:
        row = await self._one(
            "SELECT wants_ai FROM citation_checker_checks WHERE org_id = %(org)s AND id = %(id)s", id=check_id
        )
        return bool(row and row["wants_ai"])

    async def citations(self, check_id: UUID, verdict: Verdict | None, after: int, limit: int) -> list[Placed]:
        rows = await self._all(
            f"""SELECT position, {CITATION} FROM citation_checker_citations
                WHERE org_id = %(org)s AND check_id = %(id)s AND position > %(after)s
                  {"AND verdict = %(verdict)s" if verdict else ""}
                ORDER BY position LIMIT %(limit)s""",  # noqa: S608
            id=check_id, verdict=verdict.value if verdict else None, after=after, limit=limit,
        )
        return [_placed(r) for r in rows]

    async def citation(self, check_id: UUID, position: int) -> Placed | None:
        row = await self._one(
            f"""SELECT position, {CITATION} FROM citation_checker_citations
                WHERE org_id = %(org)s AND check_id = %(id)s AND position = %(position)s""",  # noqa: S608
            id=check_id, position=position,
        )
        return _placed(row) if row else None

    async def start_ai(self, check_id: UUID) -> int | None:
        row = await self._one(
            """UPDATE citation_checker_checks SET ai_status = 'working', ai_run = ai_run + 1, ai_error = NULL
               WHERE org_id = %(org)s AND id = %(id)s AND status = 'ready' AND ai_status IN ('none', 'failed')
               RETURNING ai_run""",
            id=check_id,
        )
        return row["ai_run"] if row else None

    async def save_judgement(self, check_id: UUID, run: int, judged: Placed) -> bool:
        c = judged.citation
        return await self._changed(
            """UPDATE citation_checker_citations r SET verdict = %(verdict)s, quotes = %(quotes)s,
                 rejected_quotes = %(rejected)s, explanation = %(explanation)s, warnings = %(warnings)s
               FROM citation_checker_checks c
               WHERE r.org_id = %(org)s AND r.check_id = %(id)s AND r.position = %(position)s
                 AND r.verdict = 'not-judged' AND c.org_id = r.org_id AND c.id = r.check_id
                 AND c.ai_run = %(run)s AND c.ai_status = 'working'""",
            id=check_id, run=run, position=judged.position, verdict=c.verdict.value, quotes=c.quotes,
            rejected=c.rejected_quotes, explanation=c.explanation, warnings=c.warnings,
        )

    async def finish_ai(self, check_id: UUID, run: int, error: str | None = None) -> bool:
        return await self._changed(
            """UPDATE citation_checker_checks SET ai_status = %(status)s, ai_error = %(error)s
               WHERE org_id = %(org)s AND id = %(id)s AND ai_run = %(run)s AND ai_status = 'working'""",
            id=check_id, run=run, status="failed" if error else "ready", error=error,
        )


def _check(row: Row) -> Check:
    values: Row = row | {"status": Status(row["status"]), "ai_status": AiStatus(row["ai_status"])}
    return Check(**values)


def _placed(row: Row) -> Placed:
    values: Row = row | {"verdict": Verdict(row["verdict"])}
    position = values.pop("position")
    return Placed(position, Citation(**values))


@dataclass(frozen=True)
class CheckSession:
    store: PostgresChecks
    jobs: PostgresJobs


class PostgresCheckUnits:
    def __init__(self, database: Database):
        self._database = database

    @asynccontextmanager
    async def __call__(self, org_id: UUID) -> AsyncIterator[CheckSession]:
        async with self._database.transaction(org_id) as connection:
            yield CheckSession(PostgresChecks(connection, org_id), PostgresJobs(connection))
