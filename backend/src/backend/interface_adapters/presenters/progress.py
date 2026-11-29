"""Turn counted results into the agent progress response."""

from collections.abc import Mapping
from datetime import date

from backend.entities.progress import (
    NO_RESULTS,
    DateRange,
    Period,
    ProgressPeriod,
    ResultCounts,
)
from backend.entities.results import (
    CRITERION_FOR_CATEGORY,
    CRITERION_TITLES,
    FindingCategory,
)
from backend.interface_adapters.presenters.assessments import AgentIdentity
from backend.schemas.progress import (
    AgentProgress,
    CriterionProgress,
    ProgressPoint,
)
from backend.schemas.progress import ResultCounts as ResultCountsResponse


def result_counts(counts: ResultCounts) -> ResultCountsResponse:
    return ResultCountsResponse(
        meets_criteria=counts.passes,
        needs_review=counts.needs_work,
        cannot_assess=counts.cannot_assess,
    )


def progress_point(
    period: Period,
    by_category: Mapping[FindingCategory, ResultCounts],
    call_count: int,
) -> ProgressPoint:
    counts = [by_category.get(category, NO_RESULTS) for category in FindingCategory]
    overall = sum(counts, NO_RESULTS)
    return ProgressPoint(
        start=period.first,
        end=period.last,
        call_count=call_count,
        has_results=overall.assessed > 0,
        overall=result_counts(overall),
        criteria=[
            CriterionProgress(
                id=CRITERION_FOR_CATEGORY[category],
                title=CRITERION_TITLES[CRITERION_FOR_CATEGORY[category]],
                counts=result_counts(category_counts),
            )
            for category, category_counts in zip(FindingCategory, counts, strict=True)
        ],
    )


def present_progress(
    agent: AgentIdentity,
    dates: DateRange,
    period: ProgressPeriod,
    periods: list[Period],
    findings: Mapping[date, Mapping[FindingCategory, ResultCounts]],
    calls: Mapping[date, int],
) -> AgentProgress:
    """One point per period, in order. Periods with nothing stored still appear."""
    return AgentProgress(
        agent_id=agent.id,
        agent_name=agent.name,
        period=period.value,
        from_=dates.first,
        to=dates.last,
        points=[
            progress_point(
                item, findings.get(item.bucket, {}), calls.get(item.bucket, 0)
            )
            for item in periods
        ],
    )
