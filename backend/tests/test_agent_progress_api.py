"""The daily topic timeline routes with a stand-in data access.

The real use case runs behind the routes, so these tests check what the HTTP
layer adds: who may call, how input is read, and how failures are reported.
"""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.errors import ProviderUnavailableError, RecordNotFoundError
from backend.frameworks.fixtures.providers import create_fixture_providers
from backend.main import create_app
from backend.use_cases.progress import TopicOption

ALEX = {"X-Dev-User": "agent-alex-morgan"}
MAYA = {"X-Dev-User": "manager-maya-chen"}
BILLING = TopicOption(7, "Billing", "synthetic-progress")
OTHER_BILLING = TopicOption(9, "Billing", "other-dataset")


class StoredProgress:
    """Answers like the database adapter and remembers what it was asked."""

    def __init__(self, topics=(BILLING, OTHER_BILLING), failure=None):
        self.topics = topics
        self.failure = failure
        self.topic_reads = []

    async def list_topics(self, user):
        self.topic_reads.append(user)
        if self.failure:
            raise self.failure
        return self.topics

    async def read_progress(self, user, selection):
        raise AssertionError("not used by these tests")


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
