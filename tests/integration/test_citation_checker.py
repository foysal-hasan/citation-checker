import asyncio
import json
from typing import Any
from uuid import uuid4

import httpx
import pytest

from foundation.domain.errors import Unavailable
from foundation.domain.plans import PLANS
from foundation.infrastructure.jobs import MAX_ATTEMPTS, PostgresJobs
from tests.conftest import World
from tests.unit.test_citation_checker import QUOTE, SOURCE

pytestmark = [pytest.mark.anyio, pytest.mark.integration]
BASE = "/api/v1/citation-checker"
BODY = {
    "title": "Draft",
    "draft": "Recall was 12% higher after a nap [@a]. Naps helped 84 workers [@a]. It lasted [@gone].",
    "sources": {"a": SOURCE},
}
GOOD = {"label": "supported", "quotes": [QUOTE], "explanation": "It says so."}
INVENTED = {"label": "supported", "quotes": ["An invented sentence about naps"], "explanation": "It says so."}


async def add(world: World, client: httpx.AsyncClient, **change: Any) -> dict[str, Any]:
    response = await client.post(f"{BASE}/checks", json=BODY | change)
    assert response.status_code == 202 and response.json()["status"] == "working", response.text
    await world.work()
    return (await client.get(f"{BASE}/checks/{response.json()['id']}")).json()


async def citations(client: httpx.AsyncClient, check: dict[str, Any], query: str = "") -> list[dict[str, Any]]:
    return (await client.get(f"{BASE}/checks/{check['id']}/citations{query}")).json()


async def test_scan_read_again_and_delete(world: World) -> None:
    client = await world.sign_up("sam@example.com")
    check = await add(world, client)
    assert check["status"] == "ready" and check["verdicts"] == {"not-judged": 2, "missing-source": 1}
    assert check["sources"] == 1 and check["created_by"] == "sam@example.com" and check["ai_status"] == "none"
    first, second, third = await citations(client, check)
    assert first["passages"][0]["text"].startswith("Recall") and third["verdict"] == "missing-source"
    assert await citations(client, check, "?after=1&limit=1") == [second]
    assert await citations(client, check, "?verdict=missing-source") == [third]
    url = f"{BASE}/checks/{check['id']}"
    assert (await client.get(f"{url}/material")).json() == {"draft": BODY["draft"], "sources": BODY["sources"]}
    assert (await client.get(f"{BASE}/checks")).json() == [check] and world.model.prompts == []
    assert (await client.delete(url)).status_code == 204 and (await client.get(url)).status_code == 404


async def test_the_ai_judges_and_its_quotes_are_checked(world: World) -> None:
    client = await world.sign_up("sam@example.com")
    world.model.answers = [GOOD, INVENTED]
    check = await add(world, client, ai=True)
    assert check["ai_status"] == "ready"
    assert check["verdicts"] == {"supported": 1, "needs-review": 1, "missing-source": 1}
    first, second, _ = await citations(client, check)
    assert first["quotes"] == [QUOTE] and second["rejected_quotes"] == INVENTED["quotes"] and second["warnings"]
    assert len(world.model.prompts) == 2 and SOURCE in world.model.prompts[0]
    assert (await client.post(f"{BASE}/checks/{check['id']}/judgements")).status_code == 409


async def test_without_ai_the_scan_stays_and_the_rest_can_go_on_later(world: World) -> None:
    client = await world.sign_up("sam@example.com")
    check = await add(world, client, ai=True)
    assert check["status"] == "ready" and check["ai_status"] == "failed" and "not switched on" in check["ai_error"]
    assert check["verdicts"]["not-judged"] == 2
    url = f"{BASE}/checks/{check['id']}"
    world.model.answers = [GOOD, Unavailable("The AI service is busy.")]
    assert (await client.post(f"{url}/judgements")).json()["ai_status"] == "working"
    await world.work()
    check = (await client.get(url)).json()
    assert check["verdicts"]["supported"] == 1 and "busy" in check["ai_error"]
    world.model.answers = [INVENTED]
    answers = await asyncio.gather(*(client.post(f"{url}/judgements") for _ in range(3)))
    assert sorted(r.status_code for r in answers) == [202, 409, 409]
    await world.work()
    assert (await client.get(url)).json()["ai_status"] == "ready" and len(world.model.prompts) == 4


async def test_a_repeated_or_old_job_changes_nothing(world: World) -> None:
    client = await world.sign_up("sam@example.com")
    world.model.answers = [GOOD, INVENTED]
    check = await add(world, client, ai=True)
    before = await citations(client, check)
    async with world.services.database.transaction() as db:
        org = (await (await db.execute("SELECT id FROM organizations")).fetchone())["id"]
        queue = PostgresJobs(db)
        await queue.add("citation_checker.scan", {"check_id": check["id"]}, org)
        for run in (1, 9):
            await queue.add("citation_checker.judge", {"check_id": check["id"], "run": run, "position": 1}, org)
    await world.work()
    assert await citations(client, check) == before and len(world.model.prompts) == 2


async def test_a_failing_app_gives_up_with_a_reason(world: World) -> None:
    client = await world.sign_up("sam@example.com")

    async def last_attempts() -> None:
        for _ in range(MAX_ATTEMPTS):
            await world.work()
            async with world.services.database.transaction() as db:
                await db.execute("UPDATE jobs SET run_at = now()")

    world.model.answers = [RuntimeError("bug")] * MAX_ATTEMPTS
    check = await add(world, client, ai=True)
    await last_attempts()
    check = (await client.get(f"{BASE}/checks/{check['id']}")).json()
    assert check["ai_status"] == "failed" and "app failed" in check["ai_error"]


async def test_bad_input(world: World) -> None:
    client = await world.sign_up("sam@example.com")
    failed = await add(world, client, draft="Nothing cited.")
    assert failed["status"] == "failed" and "No citations found" in failed["error"]
    assert (await client.post(f"{BASE}/checks/{failed['id']}/judgements")).status_code == 409
    many = await add(world, client, draft="Naps help [1-50]. " * 21)
    assert many["status"] == "failed" and "at most 1,000" in many["error"]
    bad: list[dict[str, Any]] = [
        {"draft": " "}, {"draft": "a\x00[1]"}, {"draft": "x" * 500_001}, {"title": "x" * 201}, {"sources": {" ": "x"}},
        {"sources": {"a": "\x00"}}, {"sources": {str(i): "x" for i in range(301)}}, {"draft": "\ud800 [1]"},
    ]
    for change in bad:
        body = json.dumps(BODY | change)
        response = await client.post(f"{BASE}/checks", content=body, headers={"content-type": "application/json"})
        assert response.status_code == 422, str(change)[:80]


async def test_a_key_with_an_accent_is_found_however_it_is_written(world: World) -> None:
    client = await world.sign_up("sam@example.com")
    check = await add(world, client, draft="Recall rose [@m\u00fcller].", sources={"mu\u0308ller": SOURCE})
    assert check["verdicts"] == {"not-judged": 1}


async def test_the_ai_judges_a_limited_number(world: World) -> None:
    client = await world.sign_up("sam@example.com")
    check = await add(world, client, draft="Naps help recall [@a]. " * 101, ai=True)
    assert check["ai_status"] == "failed" and "up to 100" in check["ai_error"] and world.model.prompts == []


async def test_customers_cannot_reach_each_other(world: World) -> None:
    ann, bob = await world.sign_up("ann@example.com"), await world.sign_up("bob@example.com")
    url = f"{BASE}/checks/{(await add(world, ann))['id']}"
    attempts = [
        bob.get(url), bob.get(f"{url}/material"), bob.get(f"{url}/citations"), bob.post(f"{url}/judgements"),
        bob.delete(url), ann.get(f"{BASE}/checks/{uuid4()}"),
    ]
    assert [r.status_code for r in await asyncio.gather(*attempts)] == [404] * len(attempts)
    assert (await bob.get(f"{BASE}/checks")).json() == []


@pytest.mark.parametrize("table", ["checks", "sources", "citations"])
async def test_the_database_itself_separates_customers(world: World, table: str) -> None:
    await add(world, await world.sign_up("sam@example.com"))
    query = f"SELECT count(*) AS n FROM citation_checker_{table}"
    async with world.services.database.transaction() as db:
        assert (await (await db.execute(query)).fetchone())["n"] == 0
        org = (await (await db.execute("SELECT id FROM organizations")).fetchone())["id"]
    async with world.services.database.transaction(org) as db:
        assert (await (await db.execute(query)).fetchone())["n"] > 0


async def test_paging_and_plan_limit(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    client = await world.sign_up("sam@example.com")
    monkeypatch.setitem(PLANS, "free", PLANS["free"].__class__(**{**vars(PLANS["free"]), "storage_items": 3}))
    large = await client.post(f"{BASE}/checks", json=BODY | {"sources": {"a": "x" * 60_000}})
    assert large.status_code == 402
    answers = await asyncio.gather(*(client.post(f"{BASE}/checks", json=BODY) for _ in range(5)))
    assert sorted(r.status_code for r in answers) == [202, 202, 202, 402, 402]
    first = (await client.get(f"{BASE}/checks?limit=2")).json()
    rest = (await client.get(f"{BASE}/checks?limit=2&before={first[-1]['id']}")).json()
    assert len({c["id"] for c in first + rest}) == 3 and len(rest) == 1
