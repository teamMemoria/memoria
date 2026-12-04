"""SQL queries counting an agent's finding results over time."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.progress import (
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
)


def _count_result(result: FindingResult):
    return func.count().filter(Finding.result == result)


def finding_count_columns():
    return (
        _count_result(FindingResult.PASS).label("passes"),
        _count_result(FindingResult.NEEDS_WORK).label("needs_work"),
        _count_result(FindingResult.CANNOT_ASSESS).label("cannot_assess"),
    )


def _counts_from_row(row) -> ResultCounts:
    return ResultCounts(
        passes=row.passes,
        needs_work=row.needs_work,
        cannot_assess=row.cannot_assess,
    )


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
        select(period_start, Finding.category, *finding_count_columns())
        .select_from(Conversation)
        .join(Audit, Audit.conversation_id == Conversation.id)
        .join(Finding, Finding.audit_id == Audit.id)
        .where(
            Conversation.organization_id == organization_id,
            Conversation.agent_id == agent_id,
            Conversation.synthetic_started_at >= window.start,
            Conversation.synthetic_started_at < window.end,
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
