"""PostgreSQL reader for an organization or Agent progress snapshot."""

from datetime import UTC, date

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.progress import DateWindow, ProgressPeriod, ResultCounts
from backend.frameworks.data_access.performance_trends import finding_count_columns
from backend.frameworks.database.models import Audit, Conversation, Finding, Topic
from backend.use_cases.progress import FindingTrend, PeriodCallCount, TopicOption


def _scoped_conversations(
    organization_id: int,
    agent_id: int | None,
    window: DateWindow,
    period: ProgressPeriod,
    topic_id: int | None,
):
    if topic_id is not None and (type(topic_id) is not int or topic_id <= 0):
        raise ValueError("Agent progress requires a positive topic ID")
    if window.start.utcoffset() is None or window.end.utcoffset() is None:
        raise ValueError("Agent progress requires a timezone-aware window")

    # Convert to a UTC wall-clock timestamp before truncation and casting to date.
    utc_time = func.timezone("UTC", Conversation.synthetic_started_at)
    clock = (
        utc_time
        if topic_id is not None
        else func.coalesce(Conversation.conversation_date, cast(utc_time, Date))
    )
    bucket = cast(func.date_trunc(period.value, clock), Date).label("period_start")
    statement = (
        select(bucket)
        .select_from(Conversation)
        .where(Conversation.organization_id == organization_id)
    )
    if agent_id is not None:
        statement = statement.where(Conversation.agent_id == agent_id)
    if topic_id is None:
        statement = statement.where(
            clock >= window.start.astimezone(UTC).date(),
            clock < window.end.astimezone(UTC).date(),
        )
    else:
        statement = statement.where(
            Conversation.topic_id == topic_id,
            Conversation.synthetic_started_at >= window.start,
            Conversation.synthetic_started_at < window.end,
        )
    return statement, bucket


async def get_agent_performance_trends(
    session: AsyncSession,
    *,
    organization_id: int,
    agent_id: int | None,
    window: DateWindow,
    period: ProgressPeriod,
    topic_id: int | None = None,
) -> list[FindingTrend]:
    """Count persisted findings by UTC period and category."""
    base, bucket = _scoped_conversations(
        organization_id, agent_id, window, period, topic_id
    )
    statement = (
        base.join(Audit)
        .join(Finding)
        .add_columns(Finding.category, *finding_count_columns())
        .group_by(bucket, Finding.category)
        .order_by(bucket, Finding.category)
    )
    rows = await session.execute(statement)
    return [
        FindingTrend(day, category, ResultCounts(passes, needs_work, cannot_assess))
        for day, category, passes, needs_work, cannot_assess in rows
    ]


async def get_agent_conversation_counts(
    session: AsyncSession,
    *,
    organization_id: int,
    agent_id: int | None,
    window: DateWindow,
    period: ProgressPeriod,
    topic_id: int | None = None,
) -> list[PeriodCallCount]:
    """Count dated calls once per UTC period, including calls awaiting findings."""
    base, bucket = _scoped_conversations(
        organization_id, agent_id, window, period, topic_id
    )
    statement = base.add_columns(func.count()).group_by(bucket).order_by(bucket)
    rows = await session.execute(statement)
    return [PeriodCallCount(day, count) for day, count in rows]


async def get_agent_archived_call_dates(
    session: AsyncSession,
    *,
    organization_id: int,
    agent_id: int,
    source_ids: tuple[str, ...],
) -> list[tuple[str, date | None, date | None]]:
    synthetic_day = cast(func.timezone("UTC", Conversation.synthetic_started_at), Date)
    rows = await session.execute(
        select(
            Conversation.original_id, Conversation.conversation_date, synthetic_day
        ).where(
            Conversation.organization_id == organization_id,
            Conversation.agent_id == agent_id,
            Conversation.source_dataset == "ABCD",
            Conversation.original_id.in_(source_ids),
        )
    )
    return [(source_id, recorded, generated) for source_id, recorded, generated in rows]


async def list_organization_topics(
    session: AsyncSession, *, organization_id: int
) -> list[TopicOption]:
    """List topics linked to conversations in the organization."""
    statement = (
        select(Topic.id, Topic.name, Topic.source_dataset)
        .where(Topic.organization_id == organization_id, Topic.conversations.any())
        .order_by(Topic.name, Topic.source_dataset, Topic.id)
    )
    rows = await session.execute(statement)
    return [TopicOption(topic_id, name, dataset) for topic_id, name, dataset in rows]
