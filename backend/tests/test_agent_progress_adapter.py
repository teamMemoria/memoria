"""Real membership/snapshot adapter, with the pending query service injected."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import text

from backend.entities.identity import CurrentUser
from backend.entities.progress import DateRange, ResultCounts
from backend.entities.results import FindingCategory
from backend.errors import ProviderUnavailableError, RecordNotFoundError
from backend.frameworks.data_access.agent_progress import (
    DatabaseAgentProgressDataAccess,
)
from backend.use_cases.progress import (
    AgentProgressInteractor,
    FindingTrend,
    PeriodCallCount,
    ProgressInput,
    TopicOption,
)
from tests.database_seed import ALEX, MAYA, NORTHWIND, UNLINKED, seed
from tests.fixtures.identities import AGENT_PERMISSIONS

SELECTION = ProgressInput(DateRange(date(2026, 11, 1), date(2026, 11, 28)), 7)
USER = CurrentUser(ALEX, NORTHWIND, AGENT_PERMISSIONS)


class ScopedQueries:
    def __init__(self, organization_id, agent_id):
        self.organization_id = organization_id
        self.agent_id = agent_id
        self.calls = []

    async def list_organization_topics(self, session, *, organization_id):
        assert organization_id == self.organization_id
        assert (
            await session.scalar(text("SHOW transaction_isolation"))
            == "repeatable read"
        )
        assert await session.scalar(text("SHOW transaction_read_only")) == "on"
        return (TopicOption(7, "Billing", "synthetic-progress"),)

    async def get_agent_performance_trends(self, session, **scope):
        self.calls.append(scope)
        assert scope["period"].value == "day"
        return (
            FindingTrend(
                date(2026, 11, 10), FindingCategory.PROCEDURE, ResultCounts(1, 3, 2)
            ),
            FindingTrend(
                date(2026, 11, 20), FindingCategory.PROCEDURE, ResultCounts(3, 1, 0)
            ),
        )

    async def get_agent_conversation_counts(self, session, **scope):
        self.calls.append(scope)
        return (
            PeriodCallCount(date(2026, 11, 10), 6),
            PeriodCallCount(date(2026, 11, 20), 4),
        )


async def test_resolves_own_membership_and_scopes_every_query_in_one_read_snapshot(
    committed_sessions,
):
    async with committed_sessions() as session:
        data = await seed(session)
        organization_id, agent_id = data.northwind.id, data.alex_agent.id
        await session.commit()
    queries = ScopedQueries(organization_id, agent_id)
    adapter = DatabaseAgentProgressDataAccess(committed_sessions, queries)
    records = await adapter.read_progress(USER, SELECTION)
    assert records.agent_id == ALEX
    assert records.topic.id == 7
    assert len(queries.calls) == 2
    for scope in queries.calls:
        assert scope["organization_id"] == organization_id
        assert scope["agent_id"] == agent_id
        assert scope["topic_id"] == 7
    assert queries.calls[0]["window"].start == datetime(2026, 11, 1, tzinfo=UTC)
    assert queries.calls[0]["window"].end == datetime(2026, 11, 29, tzinfo=UTC)
    assert await adapter.list_topics(USER) == (records.topic,)
    output = await AgentProgressInteractor(adapter).progress(USER, SELECTION)
    assert output.window.call_count == 10
    assert output.window.points[9].criteria[0].counts == ResultCounts(1, 3, 2)
    assert output.window.points[19].criteria[0].counts == ResultCounts(3, 1, 0)
    assert output.comparisons[0].first.result.counts == ResultCounts(1, 3, 2)
    assert output.comparisons[0].last.result.counts == ResultCounts(3, 1, 0)
    assert output.comparisons[0].pass_rate_change_pp == 50


@pytest.mark.parametrize(
    "user",
    [
        CurrentUser(ALEX, "other-org", AGENT_PERMISSIONS),
        CurrentUser("absent", NORTHWIND, AGENT_PERMISSIONS),
        CurrentUser(MAYA, NORTHWIND, AGENT_PERMISSIONS),
    ],
)
async def test_stored_membership_enforces_scope_and_role_even_with_forged_context(
    committed_sessions, user
):
    async with committed_sessions() as session:
        data = await seed(session)
        queries = ScopedQueries(data.northwind.id, data.alex_agent.id)
        await session.commit()
    adapter = DatabaseAgentProgressDataAccess(committed_sessions, queries)
    with pytest.raises((RecordNotFoundError, PermissionError)):
        await adapter.read_progress(user, SELECTION)
    with pytest.raises((RecordNotFoundError, PermissionError)):
        await adapter.list_topics(user)
    assert queries.calls == []


async def test_inaccessible_topic_fails_before_finding_reads(committed_sessions):
    async with committed_sessions() as session:
        data = await seed(session)
        queries = ScopedQueries(data.northwind.id, data.alex_agent.id)
        await session.commit()
    from dataclasses import replace

    with pytest.raises(RecordNotFoundError):
        await DatabaseAgentProgressDataAccess(
            committed_sessions, queries
        ).read_progress(USER, replace(SELECTION, topic_id=99))
    assert queries.calls == []


async def test_unlinked_member_has_empty_progress_and_can_read_own_topic_catalog(
    committed_sessions,
):
    async with committed_sessions() as session:
        data = await seed(session)
        queries = ScopedQueries(data.northwind.id, None)
        await session.commit()
    user = CurrentUser(UNLINKED, NORTHWIND, AGENT_PERMISSIONS)
    adapter = DatabaseAgentProgressDataAccess(committed_sessions, queries)
    output = await AgentProgressInteractor(adapter).progress(user, SELECTION)
    assert output.window.call_count == 0
    assert all(item.pass_rate_change_pp is None for item in output.comparisons)
    assert queries.calls == []
    assert (await adapter.list_topics(user))[0].id == 7


async def test_database_failures_are_unavailable_not_empty():
    from contextlib import asynccontextmanager

    from sqlalchemy.exc import OperationalError

    @asynccontextmanager
    async def offline():
        raise OperationalError("unavailable", {}, Exception("private diagnostics"))
        yield

    adapter = DatabaseAgentProgressDataAccess(offline, ScopedQueries(1, 1))
    with pytest.raises(ProviderUnavailableError):
        await adapter.read_progress(USER, SELECTION)
    with pytest.raises(ProviderUnavailableError):
        await adapter.list_topics(USER)
