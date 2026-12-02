"""The daily topic timeline routes with a stand-in data access.

The real use case runs behind the routes, so these tests check what the HTTP
layer adds: who may call, how input is read, and how failures are reported.
"""

from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.entities.progress import DateRange, ResultCounts
from backend.entities.results import FindingCategory as Category
from backend.errors import ProviderUnavailableError, RecordNotFoundError
from backend.frameworks.fixtures.providers import create_fixture_providers
from backend.main import create_app
from backend.use_cases.progress import (
    FindingTrend,
    PeriodCallCount,
    ProgressInput,
    ProgressRecords,
    TopicOption,
    WindowRecords,
)

ALEX = {"X-Dev-User": "agent-alex-morgan"}
MAYA = {"X-Dev-User": "manager-maya-chen"}
BILLING = TopicOption(7, "Billing", "synthetic-progress")
OTHER_BILLING = TopicOption(9, "Billing", "other-dataset")
RANGE = {"from": "2026-11-03", "to": "2026-11-05", "topicId": "7"}


def trend(day, passes, needs, cannot=0, category=Category.PROCEDURE):
    return FindingTrend(
        date(2026, 11, day), category, ResultCounts(passes, needs, cannot)
    )


class StoredProgress:
    """Answers like the database adapter and remembers what it was asked."""

    def __init__(
        self, topics=(BILLING, OTHER_BILLING), failure=None, trends=(), calls=()
    ):
        self.topics = topics
        self.failure = failure
        self.window = WindowRecords(tuple(trends), tuple(calls))
        self.topic_reads = []
        self.reads = []

    async def list_topics(self, user):
        self.topic_reads.append(user)
        if self.failure:
            raise self.failure
        return self.topics

    async def read_progress(self, user, selection):
        self.reads.append((user, selection))
        if self.failure:
            raise self.failure
        return ProgressRecords("agent-alex-morgan", "Alex Morgan", BILLING, self.window)


def client_for(stored):
    providers = replace(create_fixture_providers(), agent_progress=stored)
    app = create_app(providers=providers, settings=Settings(app_env="test"))
    return TestClient(app)


@pytest.fixture
def stored():
    return StoredProgress()


@pytest.fixture
def client(stored):
    return client_for(stored)


def test_an_agent_gets_their_organizations_topics(client, stored):
    response = client.get("/api/agent/progress/topics", headers=ALEX)
    assert response.status_code == 200
    assert response.json() == [
        {"id": 7, "name": "Billing", "sourceDataset": "synthetic-progress"},
        {"id": 9, "name": "Billing", "sourceDataset": "other-dataset"},
    ]
    [user] = stored.topic_reads
    assert (user.user_id, user.organization_id) == (
        "agent-alex-morgan",
        "org-northwind",
    )


def test_an_organization_with_no_topics_gets_an_empty_list():
    response = client_for(StoredProgress(topics=())).get(
        "/api/agent/progress/topics", headers=ALEX
    )
    assert response.status_code == 200
    assert response.json() == []


def test_topics_are_for_agents_only(client, stored):
    assert client.get("/api/agent/progress/topics").status_code == 401
    assert client.get("/api/agent/progress/topics", headers=MAYA).status_code == 403
    assert stored.topic_reads == []


def test_a_missing_agent_membership_is_a_404():
    stored = StoredProgress(failure=RecordNotFoundError("Agent membership not found"))
    response = client_for(stored).get("/api/agent/progress/topics", headers=ALEX)
    assert response.status_code == 404


def test_topics_need_the_database():
    app = create_app(
        providers=create_fixture_providers(), settings=Settings(app_env="test")
    )
    response = TestClient(app).get("/api/agent/progress/topics", headers=ALEX)
    assert response.status_code == 503


def test_a_database_failure_reading_topics_is_a_503():
    stored = StoredProgress(failure=ProviderUnavailableError("database unavailable"))
    response = client_for(stored).get("/api/agent/progress/topics", headers=ALEX)
    assert response.status_code == 503


def test_an_agent_gets_their_daily_timeline_for_one_topic():
    stored = StoredProgress(
        trends=[
            trend(3, 0, 2),
            trend(5, 3, 1),
            trend(5, 1, 0, 2, Category.COMPLETENESS),
        ],
        calls=[
            PeriodCallCount(date(2026, 11, 3), 1),
            PeriodCallCount(date(2026, 11, 5), 2),
        ],
    )
    response = client_for(stored).get(
        "/api/agent/progress/timeline", params=RANGE, headers=ALEX
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["agentId"], body["agentName"]) == ("agent-alex-morgan", "Alex Morgan")
    assert body["topic"] == {
        "id": 7,
        "name": "Billing",
        "sourceDataset": "synthetic-progress",
    }
    assert (body["period"], body["dateBasis"]) == ("day", "synthetic")
    window = body["window"]
    assert (window["from"], window["to"], window["callCount"]) == (
        "2026-11-03",
        "2026-11-05",
        3,
    )
    # Every day appears, the empty one included, as a gap rather than a zero.
    assert [point["start"] for point in window["points"]] == [
        "2026-11-03",
        "2026-11-04",
        "2026-11-05",
    ]
    assert window["points"][1]["hasResults"] is False
    procedure = next(item for item in body["comparisons"] if item["id"] == "procedure")
    assert procedure["first"]["date"] == "2026-11-03"
    assert procedure["last"]["date"] == "2026-11-05"
    assert procedure["passRateChangePp"] == 75
    completeness = next(
        item for item in body["comparisons"] if item["id"] == "completeness"
    )
    assert completeness["first"] == completeness["last"]
    assert completeness["passRateChangePp"] is None
    [(user, selection)] = stored.reads
    assert user.user_id == "agent-alex-morgan"
    assert selection == ProgressInput(
        DateRange(date(2026, 11, 3), date(2026, 11, 5)), 7
    )


def test_a_topic_with_no_calls_is_an_empty_timeline_not_an_error(client):
    response = client.get("/api/agent/progress/timeline", params=RANGE, headers=ALEX)
    assert response.status_code == 200
    body = response.json()
    assert body["window"]["callCount"] == 0
    assert not any(point["hasResults"] for point in body["window"]["points"])
    assert all(item["first"] is None for item in body["comparisons"])


def test_the_timeline_is_for_agents_only(client, stored):
    timeline = "/api/agent/progress/timeline"
    assert client.get(timeline, params=RANGE).status_code == 401
    assert client.get(timeline, params=RANGE, headers=MAYA).status_code == 403
    assert stored.reads == []


def test_a_topic_the_agent_cannot_see_is_a_404():
    stored = StoredProgress(failure=RecordNotFoundError("Topic not found"))
    response = client_for(stored).get(
        "/api/agent/progress/timeline", params=RANGE, headers=ALEX
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"from": "2026-11-03", "to": "2026-11-05"},
        {"from": "2026-11-03", "topicId": "7"},
        {**RANGE, "topicId": "0"},
        {**RANGE, "topicId": "-1"},
        {**RANGE, "topicId": "billing"},
        {**RANGE, "from": "2026-11-06"},
        {**RANGE, "from": "last week"},
        {**RANGE, "from": "2026-13-01"},
        {**RANGE, "from": "2025-01-01", "to": "2026-01-02"},
        {**RANGE, "from": "9999-12-31", "to": "9999-12-31"},
    ],
)
def test_invalid_timeline_input_is_a_422(client, stored, params):
    response = client.get("/api/agent/progress/timeline", params=params, headers=ALEX)
    assert response.status_code == 422
    assert stored.reads == []


def test_a_single_day_and_a_full_366_days_are_allowed(client):
    for dates in (
        {"from": "2026-11-03", "to": "2026-11-03"},
        {"from": "2024-01-01", "to": "2024-12-31"},
    ):
        response = client.get(
            "/api/agent/progress/timeline",
            params={**dates, "topicId": "7"},
            headers=ALEX,
        )
        assert response.status_code == 200


def test_the_timeline_needs_the_database():
    app = create_app(
        providers=create_fixture_providers(), settings=Settings(app_env="test")
    )
    response = TestClient(app).get(
        "/api/agent/progress/timeline", params=RANGE, headers=ALEX
    )
    assert response.status_code == 503


def test_a_database_failure_reading_the_timeline_is_a_503():
    stored = StoredProgress(failure=ProviderUnavailableError("database unavailable"))
    response = client_for(stored).get(
        "/api/agent/progress/timeline", params=RANGE, headers=ALEX
    )
    assert response.status_code == 503
