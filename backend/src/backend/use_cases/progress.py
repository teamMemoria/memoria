"""An Agent's daily findings and first-to-last change for one selected topic.

The persistence port supplies a consistent, membership-scoped snapshot. Daily
aggregation and endpoint selection belong here, independent of SQL and HTTP.
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol

from backend.entities.identity import CurrentUser, Permission
from backend.entities.progress import (
    NO_RESULTS,
    DateRange,
    ProgressPeriod,
    ResultCounts,
    periods_in,
)
from backend.entities.results import FindingCategory


@dataclass(frozen=True)
class TopicOption:
    id: int
    name: str
    source_dataset: str


@dataclass(frozen=True)
class ProgressInput:
    dates: DateRange
    topic_id: int

    def validate(self) -> None:
        if self.topic_id <= 0:
            raise ValueError("Choose a valid topic.")
        try:
            self.dates.window()
            periods_in(self.dates, ProgressPeriod.DAY)
        except OverflowError as exc:
            raise ValueError(
                "Choose dates within the supported calendar range."
            ) from exc


@dataclass(frozen=True)
class FindingTrend:
    period_start: date  # UTC conversation day, never the feedback creation date.
    category: FindingCategory
    counts: ResultCounts


@dataclass(frozen=True)
class PeriodCallCount:
    period_start: date
    count: int


@dataclass(frozen=True)
class WindowRecords:
    trends: tuple[FindingTrend, ...] = ()
    calls: tuple[PeriodCallCount, ...] = ()


@dataclass(frozen=True)
class ProgressRecords:
    agent_id: str
    agent_name: str
    topic: TopicOption
    window: WindowRecords


class AgentProgressDataAccess(Protocol):
    async def read_progress(
        self, user: CurrentUser, selection: ProgressInput
    ) -> ProgressRecords:
        """Resolve own membership/topic and read one consistent scoped snapshot.

        Reject missing membership/topic with RecordNotFoundError. An unlinked
        membership returns empty records. Dated calls without findings count.
        """
        ...

    async def list_topics(self, user: CurrentUser) -> tuple[TopicOption, ...]: ...


@dataclass(frozen=True)
class CriterionResult:
    category: FindingCategory
    counts: ResultCounts

    @property
    def assessed(self) -> int:
        return self.counts.assessed

    @property
    def pass_rate(self) -> float | None:
        return self.counts.pass_rate


@dataclass(frozen=True)
class ProgressPoint:
    start: date
    end: date
    call_count: int
    criteria: tuple[CriterionResult, ...]
    overall: ResultCounts

    @property
    def has_results(self) -> bool:
        return self.overall.assessed > 0


@dataclass(frozen=True)
class ProgressWindow:
    dates: DateRange
    call_count: int
    points: tuple[ProgressPoint, ...]


@dataclass(frozen=True)
class AssessedDay:
    date: date
    result: CriterionResult


@dataclass(frozen=True)
class CategoryComparison:
    category: FindingCategory
    first: AssessedDay | None
    last: AssessedDay | None

    @property
    def pass_rate_change_pp(self) -> float | None:
        if self.first is None or self.last is None or self.first.date == self.last.date:
            return None
        before, after = self.first.result.pass_rate, self.last.result.pass_rate
        return None if before is None or after is None else 100 * (after - before)


@dataclass(frozen=True)
class ProgressOutput:
    agent_id: str
    agent_name: str
    topic: TopicOption
    window: ProgressWindow
    comparisons: tuple[CategoryComparison, ...]
    period: ProgressPeriod = ProgressPeriod.DAY
    date_basis: Literal["synthetic"] = "synthetic"


class AgentProgressInputBoundary(Protocol):
    async def progress(
        self, user: CurrentUser, selection: ProgressInput
    ) -> ProgressOutput: ...
    async def topics(self, user: CurrentUser) -> tuple[TopicOption, ...]: ...


def _daily_window(dates: DateRange, records: WindowRecords) -> ProgressWindow:
    points = []
    for item in periods_in(dates, ProgressPeriod.DAY):
        by_category = {category: NO_RESULTS for category in FindingCategory}
        for row in records.trends:
            if row.period_start == item.bucket:
                by_category[row.category] += row.counts
        criteria = tuple(
            CriterionResult(category, by_category[category])
            for category in FindingCategory
        )
        calls = sum(
            row.count for row in records.calls if row.period_start == item.bucket
        )
        points.append(
            ProgressPoint(
                item.first,
                item.last,
                calls,
                criteria,
                sum(by_category.values(), NO_RESULTS),
            )
        )
    return ProgressWindow(
        dates, sum(point.call_count for point in points), tuple(points)
    )


class AgentProgressInteractor:
    def __init__(self, data_access: AgentProgressDataAccess):
        self._data_access = data_access

    @staticmethod
    def _require_agent(user: CurrentUser) -> None:
        if not user.has(Permission.CONVERSATIONS_READ_OWN):
            raise PermissionError("Only Agents can read their own progress.")

    async def topics(self, user: CurrentUser) -> tuple[TopicOption, ...]:
        self._require_agent(user)
        return await self._data_access.list_topics(user)

    async def progress(
        self, user: CurrentUser, selection: ProgressInput
    ) -> ProgressOutput:
        self._require_agent(user)
        selection.validate()
        records = await self._data_access.read_progress(user, selection)
        window = _daily_window(selection.dates, records.window)
        comparisons = []
        for category in FindingCategory:
            days = [
                AssessedDay(point.start, result)
                for point in window.points
                for result in point.criteria
                if result.category == category and result.assessed > 0
            ]
            comparisons.append(
                CategoryComparison(
                    category, days[0] if days else None, days[-1] if days else None
                )
            )
        return ProgressOutput(
            records.agent_id,
            records.agent_name,
            records.topic,
            window,
            tuple(comparisons),
        )
