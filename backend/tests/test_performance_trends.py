from datetime import UTC, datetime

import pytest
from sqlalchemy import inspect

from backend.entities.progress import DateWindow, ProgressPeriod
from backend.frameworks.data_access.performance_trends import (
    compare_agent_performance_windows,
    get_agent_performance_trends,
)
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


@pytest.mark.asyncio
async def test_trends_group_results_by_week_category_and_topic_in_order(
    session, default_evaluation_version
):
    org = Organization(slug="trends", name="Trends")
    agent = Agent(organization=org, external_id="agent-37", name="Agent 37")
    other_agent = Agent(organization=org, external_id="agent-other", name="Other")
    billing = Topic(
        organization=org, source_dataset="test", name="Billing", description=None
    )
    account = Topic(
        organization=org, source_dataset="test", name="Account", description=None
    )

    await add_audited_conversation(
        session,
        agent=agent,
        topic=billing,
        original_id="week-1-a",
        started_at=utc(2026, 1, 6),
        results={
            FindingCategory.PROCEDURE: FindingResult.NEEDS_WORK,
            FindingCategory.COMPLETENESS: FindingResult.CANNOT_ASSESS,
        },
        evaluation_version=default_evaluation_version,
    )
    await add_audited_conversation(
        session,
        agent=agent,
        topic=billing,
        original_id="week-1-b",
        started_at=utc(2026, 1, 8),
        results={FindingCategory.PROCEDURE: FindingResult.PASS},
        evaluation_version=default_evaluation_version,
    )
    await add_audited_conversation(
        session,
        agent=agent,
        topic=account,
        original_id="week-2",
        started_at=utc(2026, 1, 13),
        results={FindingCategory.PROCEDURE: FindingResult.PASS},
        evaluation_version=default_evaluation_version,
    )
    await add_audited_conversation(
        session,
        agent=other_agent,
        topic=billing,
        original_id="other-agent",
        started_at=utc(2026, 1, 7),
        results={FindingCategory.PROCEDURE: FindingResult.NEEDS_WORK},
        evaluation_version=default_evaluation_version,
    )

    trends = await get_agent_performance_trends(
        session,
        agent_id=agent.id,
        window=DateWindow(utc(2026, 1, 1), utc(2026, 2, 1)),
        period=ProgressPeriod.WEEK,
    )

    assert [point.period_start for point in trends] == [
        utc(2026, 1, 5),
        utc(2026, 1, 5),
        utc(2026, 1, 12),
    ]
    completeness, first_week, second_week = trends
    assert completeness.category is FindingCategory.COMPLETENESS
    assert completeness.counts.cannot_assess == 1
    assert completeness.counts.assessed == 0
    assert completeness.counts.pass_rate is None
    assert first_week.topic_name == "Billing"
    assert first_week.counts.passes == 1
    assert first_week.counts.needs_work == 1
    assert first_week.counts.pass_rate == 0.5
    assert second_week.topic_name == "Account"
    assert second_week.counts.passes == 1


@pytest.mark.asyncio
async def test_comparison_uses_half_open_windows_and_excludes_cannot_assess(
    session, default_evaluation_version
):
    org = Organization(slug="comparison", name="Comparison")
    agent = Agent(organization=org, external_id="compare-agent", name=None)
    topic = Topic(
        organization=org, source_dataset="test", name="Support", description=None
    )
    for original_id, started_at, result in [
        ("early-pass", utc(2026, 2, 1), FindingResult.PASS),
        ("early-na", utc(2026, 2, 8), FindingResult.CANNOT_ASSESS),
        ("late-pass", utc(2026, 2, 15), FindingResult.PASS),
        ("late-pass-2", utc(2026, 2, 22), FindingResult.PASS),
    ]:
        await add_audited_conversation(
            session,
            agent=agent,
            topic=topic,
            original_id=original_id,
            started_at=started_at,
            results={FindingCategory.ANSWER_SUPPORT: result},
            evaluation_version=default_evaluation_version,
        )

    comparison = await compare_agent_performance_windows(
        session,
        agent_id=agent.id,
        earlier=DateWindow(utc(2026, 2, 1), utc(2026, 2, 15)),
        later=DateWindow(utc(2026, 2, 15), utc(2026, 3, 1)),
    )

    assert len(comparison) == 1
    result = comparison[0]
    assert result.earlier.passes == 1
    assert result.earlier.cannot_assess == 1
    assert result.earlier.pass_rate == 1.0
    assert result.later.passes == 2
    assert result.later.cannot_assess == 0
    assert result.pass_rate_change == 0.0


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


async def test_weekly_category_averages_combine_topics_and_fill_empty_weeks(
    session, weekly_data
):
    from backend.frameworks.data_access.performance_trends import (
        get_agent_weekly_category_scores,
    )

    org, agent = weekly_data
    points = await get_agent_weekly_category_scores(
        session,
        organization_id=org.id,
        agent_id=agent.id,
        window=DateWindow(utc(2026, 1, 5), utc(2026, 1, 26)),
    )
    assert len(points) == 3 * len(FindingCategory)
    by_key = {(point.week_start, point.category): point for point in points}
    procedure = by_key[utc(2026, 1, 5), FindingCategory.PROCEDURE]
    assert procedure.average_score == 0.5
    assert procedure.counts.assessed == 2
    unassessable = by_key[utc(2026, 1, 5), FindingCategory.COMPLETENESS]
    assert unassessable.average_score is None
    assert unassessable.counts.cannot_assess == 1
    assert by_key[utc(2026, 1, 19), FindingCategory.PROCEDURE].average_score == 1.0
    gap = [point for point in points if point.week_start == utc(2026, 1, 12)]
    assert all(
        point.average_score is None and point.counts.assessed == 0 for point in gap
    )


async def test_overall_trend_weights_assessed_findings_and_excludes_cannot_assess(
    session, weekly_data
):
    from backend.frameworks.data_access.performance_trends import (
        get_agent_overall_trend,
    )

    org, agent = weekly_data
    points = await get_agent_overall_trend(
        session,
        organization_id=org.id,
        agent_id=agent.id,
        window=DateWindow(utc(2026, 1, 5), utc(2026, 1, 26)),
    )
    assert [point.week_start for point in points] == [
        utc(2026, 1, 5),
        utc(2026, 1, 12),
        utc(2026, 1, 19),
    ]
    assert [point.average_score for point in points] == [2 / 3, None, 1.0]
    assert points[0].counts.cannot_assess == 1
    assert all(point.category is None for point in points)


async def test_partial_weeks_and_organization_scope(session, weekly_data):
    from backend.frameworks.data_access.performance_trends import (
        get_agent_overall_trend,
    )

    org, agent = weekly_data
    points = await get_agent_overall_trend(
        session,
        organization_id=org.id,
        agent_id=agent.id,
        window=DateWindow(utc(2026, 1, 6), utc(2026, 1, 7)),
    )
    assert len(points) == 1
    assert points[0].average_score == 0.5
    scoped = await get_agent_overall_trend(
        session,
        organization_id=org.id + 10000,
        agent_id=agent.id,
        window=DateWindow(utc(2026, 1, 6), utc(2026, 1, 7)),
    )
    assert all(
        point.average_score is None and point.counts.assessed == 0 for point in scoped
    )


async def test_empty_agent_and_naive_window(session):
    from backend.frameworks.data_access.performance_trends import (
        get_agent_overall_trend,
    )

    points = await get_agent_overall_trend(
        session,
        organization_id=1000000,
        agent_id=1000000,
        window=DateWindow(utc(2026, 1, 5), utc(2026, 1, 12)),
    )
    assert len(points) == 1 and points[0].average_score is None
    with pytest.raises(ValueError, match="timezone-aware"):
        await get_agent_overall_trend(
            session,
            organization_id=1000000,
            agent_id=1000000,
            window=DateWindow(datetime(2026, 1, 5), datetime(2026, 1, 12)),
        )


async def test_weekly_scores_keep_utc_buckets_in_non_utc_sessions(session, weekly_data):
    from sqlalchemy import text

    from backend.frameworks.data_access.performance_trends import (
        get_agent_overall_trend,
    )

    org, agent = weekly_data
    await session.execute(text("SET LOCAL TIME ZONE 'America/Toronto'"))
    points = await get_agent_overall_trend(
        session,
        organization_id=org.id,
        agent_id=agent.id,
        window=DateWindow(utc(2026, 1, 5), utc(2026, 1, 12)),
    )
    assert points[0].week_start == utc(2026, 1, 5)
    assert points[0].counts.assessed == 3
    assert points[0].average_score == 2 / 3
