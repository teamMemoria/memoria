"""SQL queries counting an agent's finding results over time."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.progress import (
    NO_RESULTS,
    DateWindow,
    ProgressPeriod,
    ResultCounts,
)
from backend.frameworks.database.models import (
    Audit,
    Conversation,
    Finding,
    FindingCategory,
    FindingResult,
    Topic,
)


@dataclass(frozen=True)
class TrendPoint:
    period_start: datetime
    category: FindingCategory
    topic_id: int | None
    topic_name: str | None
    counts: ResultCounts


@dataclass(frozen=True)
class WindowComparison:
    category: FindingCategory
    topic_id: int | None
    topic_name: str | None
    earlier: ResultCounts
    later: ResultCounts

    @property
    def pass_rate_change(self) -> float | None:
        if self.earlier.pass_rate is None or self.later.pass_rate is None:
            return None
        return self.later.pass_rate - self.earlier.pass_rate


def _count_result(result: FindingResult):
    return func.count().filter(Finding.result == result)


def _base_query(agent_id: int, window: DateWindow) -> Select:
    return (
        select()
        .select_from(Conversation)
        .join(Audit, Audit.conversation_id == Conversation.id)
        .join(Finding, Finding.audit_id == Audit.id)
        .outerjoin(Topic, Topic.id == Conversation.topic_id)
        .where(
            Conversation.agent_id == agent_id,
            Conversation.synthetic_started_at >= window.start,
            Conversation.synthetic_started_at < window.end,
        )
    )


def _counts_from_row(row) -> ResultCounts:
    return ResultCounts(
        passes=row.passes,
        needs_work=row.needs_work,
        cannot_assess=row.cannot_assess,
    )


async def get_agent_performance_trends(
    session: AsyncSession,
    *,
    agent_id: int,
    window: DateWindow,
    period: ProgressPeriod = ProgressPeriod.WEEK,
) -> list[TrendPoint]:
    """Return an agent's finding counts grouped chronologically by period and topic.

    Periods are UTC calendar periods, whatever the database session's time zone.
    """
    period_start = func.date_trunc(
        period.value, Conversation.synthetic_started_at, "UTC"
    ).label("period_start")
    statement = (
        _base_query(agent_id, window)
        .add_columns(
            period_start,
            Finding.category,
            Conversation.topic_id,
            Topic.name.label("topic_name"),
            _count_result(FindingResult.PASS).label("passes"),
            _count_result(FindingResult.NEEDS_WORK).label("needs_work"),
            _count_result(FindingResult.CANNOT_ASSESS).label("cannot_assess"),
        )
        .group_by(period_start, Finding.category, Conversation.topic_id, Topic.name)
        .order_by(
            period_start,
            Finding.category,
            Conversation.topic_id.nulls_last(),
        )
    )
    rows = (await session.execute(statement)).all()
    return [
        TrendPoint(
            period_start=row.period_start,
            category=row.category,
            topic_id=row.topic_id,
            topic_name=row.topic_name,
            counts=_counts_from_row(row),
        )
        for row in rows
    ]


async def _window_counts(
    session: AsyncSession, *, agent_id: int, window: DateWindow
) -> dict[tuple[FindingCategory, int | None, str | None], ResultCounts]:
    statement = (
        _base_query(agent_id, window)
        .add_columns(
            Finding.category,
            Conversation.topic_id,
            Topic.name.label("topic_name"),
            _count_result(FindingResult.PASS).label("passes"),
            _count_result(FindingResult.NEEDS_WORK).label("needs_work"),
            _count_result(FindingResult.CANNOT_ASSESS).label("cannot_assess"),
        )
        .group_by(Finding.category, Conversation.topic_id, Topic.name)
    )
    rows = (await session.execute(statement)).all()
    return {
        (row.category, row.topic_id, row.topic_name): _counts_from_row(row)
        for row in rows
    }


async def compare_agent_performance_windows(
    session: AsyncSession,
    *,
    agent_id: int,
    earlier: DateWindow,
    later: DateWindow,
) -> list[WindowComparison]:
    """Compare result counts for two configurable half-open date windows."""
    earlier_counts = await _window_counts(session, agent_id=agent_id, window=earlier)
    later_counts = await _window_counts(session, agent_id=agent_id, window=later)
    keys = sorted(
        earlier_counts.keys() | later_counts.keys(),
        key=lambda item: (item[0].value, item[2] or "", item[1] or -1),
    )
    return [
        WindowComparison(
            category=category,
            topic_id=topic_id,
            topic_name=topic_name,
            earlier=earlier_counts.get(key, NO_RESULTS),
            later=later_counts.get(key, NO_RESULTS),
        )
        for key in keys
        for category, topic_id, topic_name in [key]
    ]


@dataclass(frozen=True)
class CategoryCounts:
    period_start: datetime
    category: FindingCategory
    counts: ResultCounts


async def get_agent_category_trends(
    session: AsyncSession,
    *,
    organization_id: int,
    agent_id: int,
    window: DateWindow,
    period: ProgressPeriod = ProgressPeriod.WEEK,
) -> list[CategoryCounts]:
    """An agent's finding counts per UTC period and category, across all topics.

    The window includes start and excludes end, so partial first and last
    periods only count calls inside it. Only periods and categories with
    findings are returned; callers decide how to show the gaps.
    """
    if any(value.utcoffset() is None for value in (window.start, window.end)):
        raise ValueError("category trend windows require timezone-aware datetimes")
    # Explicit UTC bucketing makes results independent of the DB session timezone.
    period_start = func.date_trunc(
        period.value, Conversation.synthetic_started_at, "UTC"
    ).label("period_start")
    statement = (
        _base_query(agent_id, window)
        .where(Conversation.organization_id == organization_id)
        .add_columns(
            period_start,
            Finding.category,
            _count_result(FindingResult.PASS).label("passes"),
            _count_result(FindingResult.NEEDS_WORK).label("needs_work"),
            _count_result(FindingResult.CANNOT_ASSESS).label("cannot_assess"),
        )
        .group_by(period_start, Finding.category)
        .order_by(period_start, Finding.category)
    )
    rows = (await session.execute(statement)).all()
    return [
        CategoryCounts(
            period_start=row.period_start,
            category=row.category,
            counts=_counts_from_row(row),
        )
        for row in rows
    ]
