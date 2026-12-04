"""Daily progress rules, independent of persistence and HTTP."""

from dataclasses import replace
from datetime import date

import pytest

from backend.entities.identity import (
    CurrentUser,
)
from backend.entities.progress import DateRange, ResultCounts
from backend.entities.results import FindingCategory as Category
from backend.use_cases.progress import (
    AgentProgressInteractor,
    FindingTrend,
    PeriodCallCount,
    ProgressInput,
    ProgressRecords,
    TopicOption,
    WindowRecords,
)
from tests.fixtures.identities import AGENT_PERMISSIONS, MANAGER_PERMISSIONS

AGENT = CurrentUser("agent-a", "org-a", AGENT_PERMISSIONS)
TOPIC = TopicOption(7, "Billing", "synthetic-progress")
REQUEST = ProgressInput(DateRange(date(2026, 11, 9), date(2026, 11, 21)), 7)


class StoredProgress:
    def __init__(self, trends=(), calls=()):
        self.records = ProgressRecords(
            "agent-a", "Agent A", TOPIC, WindowRecords(tuple(trends), tuple(calls))
        )
        self.reads = []
        self.topic_reads = []

    async def read_progress(self, user, selection):
        self.reads.append((user, selection))
        return self.records

    async def list_topics(self, user):
        self.topic_reads.append(user)
        return (TOPIC,)


def trend(day, passes, needs, cannot=0, category=Category.PROCEDURE):
    return FindingTrend(
        date(2026, 11, day), category, ResultCounts(passes, needs, cannot)
    )


async def test_combines_same_day_counts_and_compares_first_last_assessed_days():
    stored = StoredProgress(
        [
            trend(20, 8, 2),
            trend(10, 1, 3, 2),
            trend(10, 5, 1),
            trend(15, 18, 2),
            trend(12, 0, 0, 4, Category.COMMUNICATION),
        ],
        [
            PeriodCallCount(date(2026, 11, 10), 3),
            PeriodCallCount(date(2026, 11, 20), 2),
        ],
    )
    output = await AgentProgressInteractor(stored).progress(AGENT, REQUEST)
    assert output.period.value == "day"
    assert output.window.call_count == 5
    assert len(output.window.points) == 13
    assert output.window.points[0].start == REQUEST.dates.first
    assert output.window.points[-1].end == REQUEST.dates.last
    first_day = output.window.points[1]
    assert first_day.criteria[0].counts == ResultCounts(6, 4, 2)
    assert first_day.criteria[0].pass_rate == 0.6
    assert first_day.call_count == 3
    row = output.comparisons[0]
    assert row.first.date == date(2026, 11, 10)
    assert row.last.date == date(2026, 11, 20)
    assert row.first.result.counts == first_day.criteria[0].counts
    assert row.last.result.pass_rate == 0.8
    assert row.pass_rate_change_pp == pytest.approx(20)
    assert output.window.points[2].criteria[0].pass_rate is None
    assert output.comparisons[3].first is None
    assert output.comparisons[3].pass_rate_change_pp is None
    assert stored.reads == [(AGENT, REQUEST)]


async def test_categories_find_own_endpoints_decline_unchanged_and_zero_rate():
    stored = StoredProgress(
        [
            trend(10, 3, 1),
            trend(20, 1, 3),
            trend(12, 0, 2, category=Category.ANSWER_SUPPORT),
            trend(15, 0, 3, category=Category.ANSWER_SUPPORT),
        ]
    )
    output = await AgentProgressInteractor(stored).progress(AGENT, REQUEST)
    assert output.comparisons[0].pass_rate_change_pp == -50
    row = output.comparisons[1]
    assert row.first.date == date(2026, 11, 12)
    assert row.last.date == date(2026, 11, 15)
    assert row.first.result.pass_rate == 0
    assert row.pass_rate_change_pp == 0


@pytest.mark.parametrize(
    "trends,calls",
    [
        ([], []),
        ([trend(10, 1, 0)], [PeriodCallCount(date(2026, 11, 10), 1)]),
        ([trend(10, 3, 2), trend(10, 1, 1)], [PeriodCallCount(date(2026, 11, 10), 5)]),
        ([trend(10, 0, 0, 3)], [PeriodCallCount(date(2026, 11, 10), 1)]),
    ],
)
async def test_empty_single_day_and_cannot_only_never_claim_zero_change(trends, calls):
    output = await AgentProgressInteractor(StoredProgress(trends, calls)).progress(
        AGENT, REQUEST
    )
    assert all(row.pass_rate_change_pp is None for row in output.comparisons)
    if trends and trends[0].counts.assessed:
        assert output.comparisons[0].first == output.comparisons[0].last
        assert output.comparisons[0].first.result.pass_rate is not None
    else:
        assert output.comparisons[0].first is None


@pytest.mark.parametrize(
    "selection",
    [
        replace(REQUEST, topic_id=0),
        replace(REQUEST, topic_id=-1),
        replace(REQUEST, dates=DateRange(date(2020, 1, 1), date(2022, 1, 1))),
        replace(REQUEST, dates=DateRange(date.max, date.max)),
    ],
)
async def test_invalid_input_fails_before_persistence(selection):
    stored = StoredProgress()
    with pytest.raises(ValueError):
        await AgentProgressInteractor(stored).progress(AGENT, selection)
    assert not stored.reads


async def test_single_date_and_366_days_are_valid():
    stored = StoredProgress()
    for dates, count in [
        (DateRange(date(2026, 11, 10), date(2026, 11, 10)), 1),
        (DateRange(date(2024, 1, 1), date(2024, 12, 31)), 366),
    ]:
        result = await AgentProgressInteractor(stored).progress(
            AGENT, replace(REQUEST, dates=dates)
        )
        assert len(result.window.points) == count


async def test_topic_and_progress_require_agent_permission():
    stored = StoredProgress()
    service = AgentProgressInteractor(stored)
    assert await service.topics(AGENT) == (TOPIC,)
    manager = replace(AGENT, permissions=MANAGER_PERMISSIONS)
    with pytest.raises(PermissionError):
        await service.progress(manager, REQUEST)
    with pytest.raises(PermissionError):
        await service.topics(manager)
    assert not stored.reads
    assert stored.topic_reads == [AGENT]
