"""Turn counted results into the agent progress responses."""

from collections.abc import Mapping, Sequence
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
    CriterionComparison,
    CriterionProgress,
    ProgressEndpoint,
    ProgressPoint,
    ProgressTimeline,
    ProgressTopic,
    TimelineCriterion,
    TimelinePoint,
    TimelineWindow,
)
from backend.schemas.progress import ResultCounts as ResultCountsResponse
from backend.use_cases.progress import (
    AssessedDay,
    CategoryComparison,
    CriterionResult,
    ProgressOutput,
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


def present_topics(topics: Sequence[TopicOption]) -> list[ProgressTopic]:
    return [present_topic(topic) for topic in topics]


def timeline_criterion(result: CriterionResult) -> TimelineCriterion:
    criterion = CRITERION_FOR_CATEGORY[result.category]
    return TimelineCriterion(
        id=criterion,
        title=CRITERION_TITLES[criterion],
        counts=result_counts(result.counts),
        assessed=result.assessed,
        pass_rate=result.pass_rate,
    )


def endpoint(day: AssessedDay | None) -> ProgressEndpoint | None:
    if day is None:
        return None
    return ProgressEndpoint(day=day.date, result=timeline_criterion(day.result))


def comparison(item: CategoryComparison) -> CriterionComparison:
    criterion = CRITERION_FOR_CATEGORY[item.category]
    return CriterionComparison(
        id=criterion,
        title=CRITERION_TITLES[criterion],
        first=endpoint(item.first),
        last=endpoint(item.last),
        pass_rate_change_pp=item.pass_rate_change_pp,
    )


def present_timeline(output: ProgressOutput) -> ProgressTimeline:
    """Translate the use case's answer field by field; every number is already worked out."""
    window = output.window
    return ProgressTimeline(
        agent_id=output.agent_id,
        agent_name=output.agent_name,
        topic=present_topic(output.topic),
        period=output.period.value,
        date_basis=output.date_basis,
        window=TimelineWindow(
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
                    criteria=[timeline_criterion(item) for item in point.criteria],
                )
                for point in window.points
            ],
        ),
        comparisons=[comparison(item) for item in output.comparisons],
    )
