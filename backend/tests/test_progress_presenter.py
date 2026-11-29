"""The progress presenter, without the database: counts in, API response out."""

from datetime import date

from backend.entities.progress import (
    DateRange,
    ProgressPeriod,
    ResultCounts,
    periods_in,
)
from backend.entities.results import FindingCategory
from backend.interface_adapters.presenters.assessments import AgentIdentity
from backend.interface_adapters.presenters.progress import present_progress

AGENT = AgentIdentity(id="agent-1", name="Avery")
WEEK = DateRange(date(2026, 1, 5), date(2026, 1, 11))


def present(findings, calls=None):
    periods = periods_in(WEEK, ProgressPeriod.WEEK)
    return present_progress(
        AGENT, WEEK, ProgressPeriod.WEEK, periods, findings, calls or {}
    )


def test_overall_adds_up_every_category():
    progress = present(
        {
            date(2026, 1, 5): {
                FindingCategory.PROCEDURE: ResultCounts(2, 1, 0),
                FindingCategory.COMPLETENESS: ResultCounts(1, 0, 3),
            }
        },
        {date(2026, 1, 5): 2},
    )
    [point] = progress.points
    assert point.call_count == 2
    assert point.has_results is True
    assert point.overall.meets_criteria == 3
    assert point.overall.needs_review == 1
    assert point.overall.cannot_assess == 3


def test_every_category_appears_even_without_findings():
    [point] = present({}).points
    assert len(point.criteria) == len(FindingCategory)
    assert all(item.counts.meets_criteria == 0 for item in point.criteria)


def test_only_cannot_assess_findings_are_a_gap_not_a_failure():
    progress = present(
        {date(2026, 1, 5): {FindingCategory.PROCEDURE: ResultCounts(0, 0, 4)}}
    )
    [point] = progress.points
    assert point.has_results is False
    assert point.overall.cannot_assess == 4


def test_a_period_with_no_calls_still_appears():
    progress = present({})
    assert [(point.start, point.end) for point in progress.points] == [
        (date(2026, 1, 5), date(2026, 1, 11))
    ]
    assert progress.points[0].call_count == 0
    assert progress.points[0].has_results is False
