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
    ManagerProgressTimeline,
    ProgressPoint,
    ProgressTimeline,
    ProgressTopic,
    TimelineComparison,
    TimelineCriterion,
    TimelineEndpoint,
    TimelinePoint,
    TimelineWindow,
)
from backend.schemas.progress import ResultCounts as ResultCountsResponse
from backend.use_cases.progress import (
    AssessedDay,
    CategoryComparison,
    CriterionResult,
    ManagerProgressOutput,
    MetricBasis,
    ProgressOutput,
    ProgressWindow,
    TopicOption,
)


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


def present_topic(topic: TopicOption) -> ProgressTopic:
    return ProgressTopic(
        id=topic.id, name=topic.name, source_dataset=topic.source_dataset
    )


def _timeline_criterion(criterion: CriterionResult) -> TimelineCriterion:
    criterion_id = CRITERION_FOR_CATEGORY[criterion.category]
    return TimelineCriterion(
        id=criterion_id,
        title=CRITERION_TITLES[criterion_id],
        counts=result_counts(criterion.counts),
        assessed=criterion.assessed,
        pass_rate=criterion.pass_rate,
        average_score=criterion.average_score,
        scored_calls=len(criterion.scores) or None,
    )


def _timeline_endpoint(endpoint: AssessedDay | None) -> TimelineEndpoint | None:
    if endpoint is None:
        return None
    return TimelineEndpoint(
        date=endpoint.date, result=_timeline_criterion(endpoint.result)
    )


def _timeline_comparisons(
    categories: tuple[CategoryComparison, ...], metric_basis: MetricBasis
) -> list[TimelineComparison]:
    comparisons = []
    for comparison in categories:
        criterion_id = CRITERION_FOR_CATEGORY[comparison.category]
        comparisons.append(
            TimelineComparison(
                id=criterion_id,
                title=CRITERION_TITLES[criterion_id],
                first=_timeline_endpoint(comparison.first),
                last=_timeline_endpoint(comparison.last),
                pass_rate_change_pp=comparison.pass_rate_change_pp,
                score_change_pp=comparison.change_pp
                if metric_basis == "score"
                else None,
            )
        )
    return comparisons


def _timeline_window(window: ProgressWindow) -> TimelineWindow:
    return TimelineWindow(
        from_=window.dates.first,
        to=window.dates.last,
        call_count=window.call_count,
        points=[
            TimelinePoint(
                start=point.start,
                end=point.end,
                call_count=point.call_count,
                has_results=point.has_results,
                overall=result_counts(point.overall),
                criteria=[_timeline_criterion(item) for item in point.criteria],
            )
            for point in window.points
        ],
    )


def present_timeline(output: ProgressOutput) -> ProgressTimeline:
    return ProgressTimeline(
        agent_id=output.agent_id,
        agent_name=output.agent_name,
        topic=present_topic(output.topic) if output.topic is not None else None,
        period=output.period.value,
        date_basis=output.date_basis,
        metric_basis=output.metric_basis,
        window=_timeline_window(output.window),
        comparisons=_timeline_comparisons(output.comparisons, output.metric_basis),
    )


def present_manager_timeline(output: ManagerProgressOutput) -> ManagerProgressTimeline:
    return ManagerProgressTimeline(
        agent_id=output.agent_id,
        period="day",
        metric_basis=output.metric_basis,
        window=_timeline_window(output.window),
        comparisons=_timeline_comparisons(output.comparisons, output.metric_basis),
    )
