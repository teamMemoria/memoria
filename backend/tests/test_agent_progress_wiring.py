"""Where the daily progress use case is put together, and what it is built from."""

from dataclasses import replace

from backend.core.config import Settings
from backend.entities.identity import AGENT_PERMISSIONS, CurrentUser
from backend.frameworks.data_access import agent_progress_queries
from backend.frameworks.data_access.agent_progress import (
    DatabaseAgentProgressDataAccess,
)
from backend.frameworks.data_access.database import create_database_providers
from backend.frameworks.fixtures.providers import create_fixture_providers
from backend.main import create_app
from backend.use_cases.progress import AgentProgressInteractor, TopicOption

AGENT = CurrentUser("agent-a", "org-a", AGENT_PERMISSIONS)
TOPIC = TopicOption(7, "Billing", "synthetic-progress")


def test_the_database_providers_use_the_scoped_queries():
    providers = create_database_providers(sessions=None)
    data_access = providers.agent_progress
    assert isinstance(data_access, DatabaseAgentProgressDataAccess)
    assert data_access._queries is agent_progress_queries


async def test_the_app_builds_the_use_case_from_the_injected_data_access():
    class Stored:
        async def read_progress(self, user, selection): ...

        async def list_topics(self, user):
            return (TOPIC,)

    providers = replace(create_fixture_providers(), agent_progress=Stored())
    app = create_app(providers=providers, settings=Settings(app_env="test"))
    assert isinstance(app.state.agent_progress, AgentProgressInteractor)
    assert await app.state.agent_progress.topics(AGENT) == (TOPIC,)


def test_fixtures_have_no_progress_use_case():
    app = create_app(
        providers=create_fixture_providers(), settings=Settings(app_env="test")
    )
    assert app.state.agent_progress is None
