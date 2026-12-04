from datetime import UTC, datetime

import pytest
from sqlalchemy import inspect

from backend.entities.progress import DateWindow, ProgressPeriod
from backend.frameworks.data_access.performance_trends import get_agent_category_trends
from backend.frameworks.database.models.audit import (
    Audit,
    Finding,
    FindingCategory,
    FindingResult,
)
from backend.frameworks.database.models.conversation import Agent, Conversation, Topic
from backend.frameworks.database.models.organization import Organization


def utc(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, tzinfo=UTC)


async def add_audited_conversation(
    session,
    *,
    agent: Agent,
    topic: Topic | None,
    original_id: str,
    started_at: datetime,
    results: dict[FindingCategory, FindingResult],
    evaluation_version,
) -> None:
    conversation = Conversation(
        organization=agent.organization,
        source_dataset="test",
        original_id=original_id,
        channel="voice",
        conversation_date=None,
        synthetic_started_at=started_at,
        agent=agent,
        topic=topic,
        curated_id=None,
        source_fields={},
        customer_record=None,
    )
    audit = Audit(
        organization=agent.organization,
        conversation=conversation,
        evaluation_form_version=evaluation_version,
    )
    audit.findings = [
        Finding(
            organization=agent.organization,
            category=category,
            result=result,
            feedback="test",
        )
        for category, result in results.items()
    ]
    session.add(audit)
    await session.flush()


def test_date_window_rejects_empty_or_reversed_ranges():
    with pytest.raises(ValueError, match="start must be before end"):
        DateWindow(utc(2026, 1, 2), utc(2026, 1, 2))


@pytest.mark.asyncio
async def test_performance_trend_index_exists(session):
    def index_names(sync_session):
        return {
            index["name"]
            for index in inspect(sync_session.connection()).get_indexes("conversations")
        }

    names = await session.run_sync(index_names)
    assert "ix_conversations_agent_started_topic" in names


@pytest.fixture
async def weekly_data(session, default_evaluation_version):
    org = Organization(slug="weekly-scores", name="Weekly scores")
    agent = Agent(organization=org, external_id="weekly-agent")
    other = Agent(organization=org, external_id="other-weekly-agent")
    topic_a = Topic(organization=org, source_dataset="test", name="A")
    topic_b = Topic(organization=org, source_dataset="test", name="B")
    samples = [
        (
            agent,
            topic_a,
            utc(2026, 1, 5),
            {
                FindingCategory.PROCEDURE: FindingResult.PASS,
                FindingCategory.COMPLETENESS: FindingResult.CANNOT_ASSESS,
            },
        ),
        (
            agent,
            topic_b,
            utc(2026, 1, 6),
            {
                FindingCategory.PROCEDURE: FindingResult.NEEDS_WORK,
                FindingCategory.COMMUNICATION: FindingResult.PASS,
            },
        ),
        (
            agent,
            topic_a,
            utc(2026, 1, 20),
            {FindingCategory.PROCEDURE: FindingResult.PASS},
        ),
        (
            agent,
            topic_a,
            utc(2026, 1, 26),
            {FindingCategory.PROCEDURE: FindingResult.NEEDS_WORK},
        ),
        (
            other,
            topic_a,
            utc(2026, 1, 7),
            {FindingCategory.PROCEDURE: FindingResult.NEEDS_WORK},
        ),
    ]
    for index, (owner, topic, started, results) in enumerate(samples):
        await add_audited_conversation(
            session,
            agent=owner,
            topic=topic,
            original_id=f"weekly-{index}",
            started_at=started,
            results=results,
            evaluation_version=default_evaluation_version,
        )
    return org, agent


async def category_trends(session, organization_id, agent_id, start, end, period):
    points = await get_agent_category_trends(
        session,
        organization_id=organization_id,
        agent_id=agent_id,
        window=DateWindow(start, end),
        period=period,
    )
    return {(point.period_start, point.category): point.counts for point in points}


async def test_category_trends_combine_topics_and_skip_empty_weeks(
    session, weekly_data
):
    org, agent = weekly_data
    counts = await category_trends(
        session,
        org.id,
        agent.id,
        utc(2026, 1, 5),
        utc(2026, 1, 26),
        ProgressPeriod.WEEK,
    )
    procedure = counts[utc(2026, 1, 5), FindingCategory.PROCEDURE]
    assert procedure.assessed == 2
    assert procedure.pass_rate == 0.5
    unassessable = counts[utc(2026, 1, 5), FindingCategory.COMPLETENESS]
    assert unassessable.pass_rate is None
    assert unassessable.cannot_assess == 1
    assert counts[utc(2026, 1, 19), FindingCategory.PROCEDURE].pass_rate == 1.0
    assert not any(week == utc(2026, 1, 12) for week, _ in counts)


async def test_category_trends_group_by_month(session, weekly_data):
    org, agent = weekly_data
    counts = await category_trends(
        session,
        org.id,
        agent.id,
        utc(2026, 1, 1),
        utc(2026, 2, 1),
        ProgressPeriod.MONTH,
    )
    procedure = counts[utc(2026, 1, 1), FindingCategory.PROCEDURE]
    # The other agent's needs-work finding on 7 January is not counted.
    assert (procedure.passes, procedure.needs_work) == (2, 2)


async def test_partial_periods_and_organization_scope(session, weekly_data):
    org, agent = weekly_data
    counts = await category_trends(
        session, org.id, agent.id, utc(2026, 1, 6), utc(2026, 1, 7), ProgressPeriod.WEEK
    )
    assert counts[utc(2026, 1, 5), FindingCategory.PROCEDURE].needs_work == 1
    assert counts[utc(2026, 1, 5), FindingCategory.COMMUNICATION].passes == 1
    assert len(counts) == 2
    scoped = await category_trends(
        session,
        org.id + 10000,
        agent.id,
        utc(2026, 1, 6),
        utc(2026, 1, 7),
        ProgressPeriod.WEEK,
    )
    assert scoped == {}


async def test_category_trends_require_timezone_aware_windows(session):
    with pytest.raises(ValueError, match="timezone-aware"):
        await category_trends(
            session,
            1000000,
            1000000,
            datetime(2026, 1, 5),
            datetime(2026, 1, 12),
            ProgressPeriod.WEEK,
        )


async def test_category_trends_keep_utc_periods_in_non_utc_sessions(
    session, weekly_data
):
    from sqlalchemy import text

    org, agent = weekly_data
    await session.execute(text("SET LOCAL TIME ZONE 'America/Toronto'"))
    counts = await category_trends(
        session,
        org.id,
        agent.id,
        utc(2026, 1, 5),
        utc(2026, 1, 12),
        ProgressPeriod.WEEK,
    )
    assert counts[utc(2026, 1, 5), FindingCategory.PROCEDURE].assessed == 2
    assert counts[utc(2026, 1, 5), FindingCategory.COMMUNICATION].assessed == 1
