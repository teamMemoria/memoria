from datetime import date
from unittest.mock import AsyncMock

import pytest

from backend.entities.identity import CurrentUser
from backend.entities.progress import DateRange, ResultCounts
from backend.entities.results import FindingCategory
from backend.use_cases.progress import (
    AgentProgressDataAccess,
    AgentProgressInteractor,
    FindingTrend,
    PeriodCallCount,
    ProgressInput,
    ProgressRecords,
    ScoredConversation,
    WindowRecords,
)
from tests.fixtures.identities import AGENT_PERMISSIONS


async def test_scores_and_counts_keep_their_daily_buckets_in_a_full_year():
    first, last = date(2024, 1, 1), date(2024, 12, 31)
    outside = date(2025, 1, 1)
    procedure = FindingCategory.PROCEDURE
    window = WindowRecords(
        trends=(
            FindingTrend(outside, procedure, ResultCounts(99, 0, 0)),
            FindingTrend(first, procedure, ResultCounts(1, 0, 2)),
            FindingTrend(first, procedure, ResultCounts(0, 1, 0)),
        ),
        calls=(
            PeriodCallCount(first, 2),
            PeriodCallCount(outside, 100),
            PeriodCallCount(first, 3),
        ),
        scored_conversations=(
            ScoredConversation(last, ((procedure, 90),)),
            ScoredConversation(first, ((procedure, 0),)),
            ScoredConversation(outside, ((procedure, 99),)),
            ScoredConversation(first, ((procedure, 30),)),
            ScoredConversation(first, ()),
        ),
    )
    stored = AsyncMock(spec=AgentProgressDataAccess)
    stored.read_progress.return_value = ProgressRecords(
        "agent", "Agent", None, window, "score"
    )
    user = CurrentUser("agent", "org", AGENT_PERMISSIONS)
    output = await AgentProgressInteractor(stored).progress(
        user, ProgressInput(DateRange(first, last))
    )

    assert output.metric_basis == "score"
    assert len(output.window.points) == 366
    assert output.window.call_count == 9
    start, empty, end = (
        output.window.points[0],
        output.window.points[1],
        output.window.points[-1],
    )
    assert (start.start, start.call_count, start.overall) == (
        first,
        8,
        ResultCounts(1, 1, 2),
    )
    assert empty.call_count == 0
    assert not empty.has_results
    assert (end.start, end.call_count) == (last, 1)
    assert tuple(row.category for row in output.comparisons) == tuple(FindingCategory)
    comparison = output.comparisons[0]
    assert comparison.first.date == first
    assert comparison.first.result.scores == (0, 30)
    assert comparison.first.result.average_score == 0.15
    assert comparison.last.date == last
    assert comparison.last.result.average_score == 0.9
    assert comparison.pass_rate_change_pp is None
    assert comparison.change_pp == pytest.approx(75)
