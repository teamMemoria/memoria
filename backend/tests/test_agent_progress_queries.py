"""PostgreSQL coverage of the topic-scoped progress reader."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text, update

from backend.entities.identity import CurrentUser
from backend.entities.progress import (
    DateRange,
    DateWindow,
    ProgressPeriod,
    ResultCounts,
)
from backend.entities.results import FindingCategory, FindingResult
from backend.frameworks.data_access import agent_progress_queries as queries
from backend.frameworks.data_access.agent_progress import (
    DatabaseAgentProgressDataAccess,
)
from backend.frameworks.database.models import (
    Agent,
    Audit,
    Conversation,
    Finding,
    Organization,
    Topic,
)
from backend.use_cases.progress import (
    FindingTrend,
    PeriodCallCount,
    ProgressInput,
    TopicOption,
)
from tests.database_seed import ALEX, NORTHWIND, seed
from tests.fixtures.identities import AGENT_PERMISSIONS

FIRST = date(2026, 11, 4)
MIDDLE = date(2026, 11, 5)
LAST = date(2026, 11, 6)
DATES = DateRange(FIRST, LAST)
PROCEDURE = FindingCategory.PROCEDURE
COMPLETENESS = FindingCategory.COMPLETENESS
PASS = FindingResult.PASS
NEEDS_WORK = FindingResult.NEEDS_WORK
CANNOT_ASSESS = FindingResult.CANNOT_ASSESS


@pytest.fixture
async def progress_data(session, default_evaluation_version):
    org = Organization(slug="daily-progress", name="Progress")
    foreign_org = Organization(slug="other-progress-org", name="Other Progress")
    agent = Agent(organization=org, external_id="agent")
    teammate = Agent(organization=org, external_id="teammate")
    foreign_agent = Agent(organization=foreign_org, external_id="agent")
    selected = Topic(organization=org, source_dataset="Dataset A", name="Billing")
    same_name = Topic(organization=org, source_dataset="Dataset B", name="Billing")
    empty = Topic(organization=org, source_dataset="Dataset A", name="Empty")
    foreign_topic = Topic(
        organization=foreign_org, source_dataset="Dataset A", name="Billing"
    )
    session.add(empty)
    window = DATES.window()
    samples = [
        (agent, selected, window.start - timedelta(microseconds=1), {PROCEDURE: PASS}),
        (agent, selected, window.start, {PROCEDURE: PASS, COMPLETENESS: CANNOT_ASSESS}),
        (agent, selected, window.start + timedelta(hours=23), {PROCEDURE: NEEDS_WORK}),
        (agent, selected, window.start + timedelta(days=1), None),
        (
            agent,
            selected,
            window.end - timedelta(microseconds=1),
            {PROCEDURE: CANNOT_ASSESS},
        ),
        (agent, selected, window.end, {PROCEDURE: PASS}),
        (agent, selected, None, {PROCEDURE: PASS}),
        (agent, same_name, window.start, {PROCEDURE: PASS}),
        (teammate, selected, window.start, {PROCEDURE: PASS}),
        (foreign_agent, foreign_topic, window.start, {PROCEDURE: PASS}),
    ]
    for index, (owner, topic, started_at, results) in enumerate(samples):
        call = Conversation(
            organization=owner.organization,
            agent=owner,
            topic=topic,
            source_dataset=topic.source_dataset,
            original_id=f"daily-progress-{index}",
            channel="voice",
            conversation_date=MIDDLE,
            synthetic_started_at=started_at,
        )
        session.add(call)
        if results is not None:
            session.add(
                Audit(
                    organization=owner.organization,
                    conversation=call,
                    evaluation_form_version=default_evaluation_version,
                    created_at=window.end + timedelta(days=10),
                    findings=[
                        Finding(
                            organization=owner.organization,
                            category=category,
                            result=result,
                            feedback="Synthetic finding.",
                        )
                        for category, result in results.items()
                    ],
                )
            )
    await session.flush()
    scope = {
        "organization_id": org.id,
        "agent_id": agent.id,
        "window": window,
        "period": ProgressPeriod.DAY,
        "topic_id": selected.id,
    }
    topics = [
        TopicOption(t.id, t.name, t.source_dataset)
        for t in (selected, same_name, empty)
    ]
    return scope, topics, foreign_org.id, foreign_topic.id


@pytest.mark.parametrize("timezone", ["UTC", "America/Toronto", "Pacific/Auckland"])
async def test_daily_totals_use_synthetic_utc_days_and_half_open_window(
    session, progress_data, timezone
):
    scope, _, _, _ = progress_data
    await session.execute(
        text("SELECT set_config('TimeZone', :zone, true)"), {"zone": timezone}
    )

    assert await queries.get_agent_performance_trends(session, **scope) == [
        FindingTrend(FIRST, COMPLETENESS, ResultCounts(0, 0, 1)),
        FindingTrend(FIRST, PROCEDURE, ResultCounts(1, 1, 0)),
        FindingTrend(LAST, PROCEDURE, ResultCounts(0, 0, 1)),
    ]
    assert await queries.get_agent_conversation_counts(session, **scope) == [
        PeriodCallCount(FIRST, 2),
        PeriodCallCount(MIDDLE, 1),
        PeriodCallCount(LAST, 1),
    ]


@pytest.mark.parametrize(
    ("period", "period_start"),
    [
        (ProgressPeriod.WEEK, date(2026, 11, 2)),
        (ProgressPeriod.MONTH, date(2026, 11, 1)),
    ],
)
async def test_scoped_reads_support_partial_week_and_month_buckets(
    session, progress_data, period, period_start
):
    scope, _, _, _ = progress_data
    scope = scope | {"period": period}
    assert await queries.get_agent_performance_trends(session, **scope) == [
        FindingTrend(period_start, COMPLETENESS, ResultCounts(0, 0, 1)),
        FindingTrend(period_start, PROCEDURE, ResultCounts(1, 1, 1)),
    ]
    assert await queries.get_agent_conversation_counts(session, **scope) == [
        PeriodCallCount(period_start, 4),
    ]


async def test_topic_and_organization_scope_for_both_reads(session, progress_data):
    scope, (_, same_name, empty), foreign_org, foreign_topic = progress_data
    same_name_scope = scope | {"topic_id": same_name.id}
    assert await queries.get_agent_performance_trends(session, **same_name_scope) == [
        FindingTrend(FIRST, PROCEDURE, ResultCounts(1, 0, 0)),
    ]
    assert await queries.get_agent_conversation_counts(session, **same_name_scope) == [
        PeriodCallCount(FIRST, 1),
    ]
    for overrides in (
        {"topic_id": empty.id},
        {"topic_id": foreign_topic},
        {"organization_id": foreign_org},
        {"window": DateRange(MIDDLE, MIDDLE).window(), "topic_id": same_name.id},
    ):
        selection = scope | overrides
        assert await queries.get_agent_performance_trends(session, **selection) == []
        assert await queries.get_agent_conversation_counts(session, **selection) == []


async def test_topic_options_require_calls_and_keep_same_names(session, progress_data):
    scope, (selected, same_name, _), foreign_org, foreign_topic = progress_data
    assert await queries.list_organization_topics(
        session, organization_id=scope["organization_id"]
    ) == [selected, same_name]
    assert await queries.list_organization_topics(
        session, organization_id=foreign_org
    ) == [
        TopicOption(foreign_topic, "Billing", "Dataset A"),
    ]


async def test_both_reads_reject_unscoped_input(session):
    scope = {
        "organization_id": 1,
        "agent_id": 1,
        "window": DATES.window(),
        "period": ProgressPeriod.DAY,
        "topic_id": 1,
    }
    for read in (
        queries.get_agent_performance_trends,
        queries.get_agent_conversation_counts,
    ):
        with pytest.raises(ValueError, match="positive topic ID"):
            await read(session, **(scope | {"topic_id": 0}))
        naive_window = DateWindow(datetime(2026, 11, 4), datetime(2026, 11, 5))
        with pytest.raises(ValueError, match="timezone-aware"):
            await read(session, **(scope | {"window": naive_window}))


async def test_reader_supplies_a_real_progress_snapshot(committed_sessions):
    async with committed_sessions() as session:
        data = await seed(session)
        await session.execute(
            update(Conversation)
            .where(Conversation.id.in_((data.assessed.id, data.processing.id)))
            .values(synthetic_started_at=datetime(2026, 11, 4, tzinfo=UTC))
        )
        await session.commit()

    adapter = DatabaseAgentProgressDataAccess(committed_sessions, queries)
    user = CurrentUser(ALEX, NORTHWIND, AGENT_PERMISSIONS)
    records = await adapter.read_progress(
        user, ProgressInput(DATES, data.assessed.topic_id)
    )
    assert records.topic == TopicOption(data.assessed.topic_id, "Refunds", "Synthetic")
    assert records.window.calls == (PeriodCallCount(FIRST, 2),)
    assert (
        FindingTrend(FIRST, PROCEDURE, ResultCounts(0, 1, 0)) in records.window.trends
    )
