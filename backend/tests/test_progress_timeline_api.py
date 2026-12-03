"""HTTP contract for the Agent's topic-scoped daily progress."""

from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from backend.core.config import Settings
from backend.data.seed_progress_demo import AGENT_ID, DATASET, seed_progress_demo
from backend.frameworks.database.models import Conversation, Topic
from backend.frameworks.fixtures.providers import create_fixture_providers
from backend.main import create_app
from backend.use_cases.progress import AgentProgressInteractor
from tests.conftest import TEST_DATABASE_URL
from tests.database_seed import ALEX, MAYA, seed

TOPICS = "/api/agent/progress/topics"
TIMELINE = "/api/agent/progress/timeline"
QUERY = {"from": "2026-11-04", "to": "2026-11-20", "topicId": 1}
AGENT_HEADER = {"X-Dev-User": ALEX}


class UnexpectedRead:
    async def read_progress(self, user, selection):
        raise AssertionError("Invalid requests must fail before querying progress")

    async def list_topics(self, user):
        raise AssertionError("Unauthorized requests must fail before querying topics")


@pytest.fixture
def client():
    app = create_app(
        providers=create_fixture_providers(),
        settings=Settings(app_env="test"),
        agent_progress=AgentProgressInteractor(UnexpectedRead()),
    )
    with TestClient(app) as client:
        yield client


@pytest.mark.parametrize("path", [TOPICS, TIMELINE])
def test_new_routes_require_an_agent(client, path):
    params = QUERY if path == TIMELINE else {}
    assert client.get(path, params=params).status_code == 401
    assert (
        client.get(path, params=params, headers={"X-Dev-User": MAYA}).status_code == 403
    )


@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-11-04", "to": "2026-11-20"},
        {"from": "2026-11-04", "topicId": 1},
        {**QUERY, "topicId": 0},
        {**QUERY, "agentId": "someone-else"},
        {**QUERY, "period": "week"},
        {**QUERY, "from": "2026-02-30"},
        {**QUERY, "to": "2026-11-03"},
        {**QUERY, "to": "2027-11-05"},
        {**QUERY, "to": "9999-12-31"},
    ],
)
def test_invalid_timeline_queries_are_rejected(client, params):
    assert client.get(TIMELINE, params=params, headers=AGENT_HEADER).status_code == 422


def test_missing_progress_data_access_returns_503():
    app = create_app(
        providers=create_fixture_providers(), settings=Settings(app_env="test")
    )
    with TestClient(app) as client:
        assert client.get(TOPICS, headers=AGENT_HEADER).status_code == 503
        assert (
            client.get(TIMELINE, params=QUERY, headers=AGENT_HEADER).status_code == 503
        )


async def test_topic_timeline_uses_one_scoped_postgresql_snapshot(committed_sessions):
    async with committed_sessions() as session:
        other_org = await seed(session)
        await seed_progress_demo(session)
        billing_id = await session.scalar(
            select(Topic.id).where(
                Topic.name == "Billing", Topic.source_dataset == DATASET
            )
        )
        unlinked_topic_id = await session.scalar(
            select(Topic.id).where(
                Topic.name == "No conversations", Topic.source_dataset == DATASET
            )
        )
        await session.execute(
            update(Conversation)
            .where(
                Conversation.source_dataset == DATASET,
                Conversation.original_id == "earlier-billing-1",
            )
            .values(synthetic_started_at=datetime(2026, 11, 4, 13, tzinfo=UTC))
        )
        await session.execute(
            update(Conversation)
            .where(
                Conversation.source_dataset == DATASET,
                Conversation.original_id == "processing",
            )
            .values(
                topic_id=billing_id,
                synthetic_started_at=datetime(2026, 11, 10, tzinfo=UTC),
            )
        )
        await session.commit()

    app = create_app(settings=Settings(app_env="test", database_url=TEST_DATABASE_URL))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
            headers={"X-Dev-User": AGENT_ID},
        ) as client,
    ):
        response = await client.get(TOPICS)
        assert response.status_code == 200, response.text
        topics = {topic["name"]: topic for topic in response.json()}
        assert set(topics) == {"Billing", "Account"}
        assert topics["Billing"] == {
            "id": billing_id,
            "name": "Billing",
            "sourceDataset": DATASET,
        }

        async def timeline(start, end, topic_id=billing_id):
            response = await client.get(
                TIMELINE, params={"from": start, "to": end, "topicId": topic_id}
            )
            assert response.status_code == 200, response.text
            return response.json()

        for inaccessible_topic_id in (other_org.assessed.topic_id, unlinked_topic_id):
            response = await client.get(
                TIMELINE, params={**QUERY, "topicId": inaccessible_topic_id}
            )
            assert response.status_code == 404, response.text

        result = await timeline("2026-11-04", "2026-11-20")
        assert result["agentId"] == AGENT_ID
        assert result["topic"] == topics["Billing"]
        assert (result["period"], result["dateBasis"]) == ("day", "synthetic")
        window = result["window"]
        assert (window["from"], window["to"], window["callCount"]) == (
            "2026-11-04",
            "2026-11-20",
            10,
        )
        assert len(window["points"]) == 17
        first = window["points"][0]
        assert (first["start"], first["end"], first["callCount"]) == (
            "2026-11-04",
            "2026-11-04",
            2,
        )
        assert first["criteria"][0] == {
            "id": "procedure",
            "title": "Procedure",
            "counts": {"meetsCriteria": 1, "needsReview": 1, "cannotAssess": 0},
            "assessed": 2,
            "passRate": 0.5,
        }
        assert [point["callCount"] for point in window["points"][5:7]] == [0, 1]
        assert window["points"][6]["hasResults"] is False
        assert window["points"][6]["criteria"][0]["passRate"] is None
        procedure, answer, completeness, style = result["comparisons"]
        assert procedure["first"] == {
            "date": first["start"],
            "result": first["criteria"][0],
        }
        assert procedure["last"]["date"] == "2026-11-20"
        assert [
            item["passRateChangePp"]
            for item in (procedure, answer, completeness, style)
        ] == [50, 0, -100, None]
        assert style["first"] is style["last"] is None

        single_day = await timeline("2026-11-05", "2026-11-05")
        procedure = single_day["comparisons"][0]
        assert procedure["first"] == procedure["last"]
        assert procedure["first"]["result"]["passRate"] == 0
        assert procedure["passRateChangePp"] is None

        cannot = await timeline("2026-12-01", "2026-12-01")
        assert cannot["window"]["callCount"] == 1
        assert cannot["window"]["points"][0]["overall"]["cannotAssess"] == 4
        assert all(
            item["first"] is item["last"] is None for item in cannot["comparisons"]
        )

        empty = await timeline("2026-11-10", "2026-11-10", topics["Account"]["id"])
        assert empty["window"]["callCount"] == 0
        assert empty["window"]["points"][0]["criteria"][0]["passRate"] is None
