"""The daily topic timeline read from PostgreSQL through the API.

Alex's seeded Refunds calls get synthetic start times on 4–6 November 2026:
an assessed call on the 4th, one still processing on the 5th and a reviewed
call on the 6th. Sam's call and Harbor's call share the 4th and must never be
counted for Alex.
"""

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import update

from backend.core.config import Settings
from backend.frameworks.data_access.database import create_database_providers
from backend.frameworks.database.models import Conversation
from backend.main import create_app
from tests.database_seed import ALEX, MAYA, seed

DATES = {"from": "2026-11-04", "to": "2026-11-06"}


def november(day: int) -> datetime:
    return datetime(2026, 11, day, 12, 0, tzinfo=UTC)


@pytest.fixture
async def data(committed_sessions):
    async with committed_sessions() as session:
        result = await seed(session)
        for conversation, started in [
            (result.assessed, november(4)),
            (result.processing, november(5)),
            (result.reviewed, november(6)),
            (result.sam_call, november(4)),
            (result.harbor_call, november(4)),
        ]:
            await session.execute(
                update(Conversation)
                .where(Conversation.id == conversation.id)
                .values(synthetic_started_at=started)
            )
        await session.commit()
    return result


async def get(sessions, path, user, **params):
    app = create_app(
        providers=create_database_providers(sessions),
        settings=Settings(app_env="test"),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, params=params, headers={"X-Dev-User": user})


async def test_an_agent_lists_only_their_organizations_topics(committed_sessions, data):
    response = await get(committed_sessions, "/api/agent/progress/topics", ALEX)
    assert response.status_code == 200
    assert response.json() == [
        {"id": data.assessed.topic_id, "name": "Refunds", "sourceDataset": "Synthetic"}
    ]


async def test_an_agent_reads_their_own_daily_timeline(committed_sessions, data):
    response = await get(
        committed_sessions,
        "/api/agent/progress/timeline",
        ALEX,
        topicId=data.assessed.topic_id,
        **DATES,
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["agentId"], body["agentName"]) == (ALEX, "Alex Morgan")
    # Sam's call on the 4th is the same topic and day, but not Alex's.
    assert body["window"]["callCount"] == 3
    assessed, processing, reviewed = body["window"]["points"]
    assert (assessed["callCount"], assessed["hasResults"]) == (1, True)
    # A call still being processed counts as a call, with no results yet.
    assert (processing["callCount"], processing["hasResults"]) == (1, False)
    assert (reviewed["callCount"], reviewed["hasResults"]) == (1, True)

    by_id = {item["id"]: item for item in body["comparisons"]}
    # Procedure needed work on both days: a real 0% both times, so no change.
    procedure = by_id["procedure"]
    assert (procedure["first"]["date"], procedure["last"]["date"]) == (
        "2026-11-04",
        "2026-11-06",
    )
    assert procedure["first"]["result"]["passRate"] == 0
    assert procedure["passRateChangePp"] == 0
    # Completeness could not be assessed on the 4th, so the 6th is its only day.
    completeness = by_id["completeness"]
    assert completeness["first"] == completeness["last"]
    assert completeness["first"]["date"] == "2026-11-06"
    assert completeness["passRateChangePp"] is None


async def test_another_organizations_topic_is_not_found(committed_sessions, data):
    response = await get(
        committed_sessions,
        "/api/agent/progress/timeline",
        ALEX,
        topicId=data.harbor_call.topic_id,
        **DATES,
    )
    assert response.status_code == 404


async def test_managers_cannot_use_the_agent_timeline(committed_sessions, data):
    response = await get(
        committed_sessions,
        "/api/agent/progress/timeline",
        MAYA,
        topicId=data.assessed.topic_id,
        **DATES,
    )
    assert response.status_code == 403
