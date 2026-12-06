"""Daily results and first-to-last change for Agent and Manager views.

The persistence port supplies a consistent, membership-scoped snapshot. Daily
aggregation and endpoint selection belong here, independent of SQL and HTTP.
"""

from collections import Counter, defaultdict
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

MetricBasis = Literal["pass-rate", "score"]


@dataclass(frozen=True)
class TopicOption:
    id: int
    name: str
    source_dataset: str


@dataclass(frozen=True)
class AgentOption:
    id: str
    name: str


@dataclass(frozen=True)
class ProgressInput:
    dates: DateRange
    topic_id: int | None = None

    def validate(self) -> None:
        if self.topic_id is not None and self.topic_id <= 0:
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
class ScoredConversation:
    day: date
    scores: tuple[tuple[FindingCategory, float], ...]


@dataclass(frozen=True)
class WindowRecords:
    trends: tuple[FindingTrend, ...] = ()
    calls: tuple[PeriodCallCount, ...] = ()
    scored_conversations: tuple[ScoredConversation, ...] = ()


@dataclass(frozen=True)
class ProgressRecords:
    agent_id: str
    agent_name: str
    topic: TopicOption | None
    window: WindowRecords
    metric_basis: MetricBasis = "pass-rate"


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


class ManagerProgressDataAccess(Protocol):
    async def read_team_progress(
        self, user: CurrentUser, dates: DateRange, agent_id: str | None
    ) -> tuple[WindowRecords, MetricBasis]: ...

    async def list_agents(self, user: CurrentUser) -> tuple[AgentOption, ...]: ...


@dataclass(frozen=True)
class CriterionResult:
    category: FindingCategory
    counts: ResultCounts
    scores: tuple[float, ...] = ()

    @property
    def assessed(self) -> int:
        return self.counts.assessed

    @property
    def pass_rate(self) -> float | None:
        return self.counts.pass_rate

    @property
    def average_score(self) -> float | None:
        return sum(self.scores) / (100 * len(self.scores)) if self.scores else None

    @property
    def value(self) -> float | None:
        return self.average_score if self.scores else self.pass_rate


@dataclass(frozen=True)
class ProgressPoint:
    start: date
    end: date
    call_count: int
    criteria: tuple[CriterionResult, ...]
    overall: ResultCounts

    @property
    def has_results(self) -> bool:
        return any(item.value is not None for item in self.criteria)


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
        if self.first is not None and self.first.result.scores:
            return None
        return self.change_pp

    @property
    def change_pp(self) -> float | None:
        if self.first is None or self.last is None or self.first.date == self.last.date:
            return None
        before, after = self.first.result.value, self.last.result.value
        return None if before is None or after is None else 100 * (after - before)


@dataclass(frozen=True)
class ProgressOutput:
    agent_id: str
    agent_name: str
    topic: TopicOption | None
    window: ProgressWindow
    comparisons: tuple[CategoryComparison, ...]
    period: ProgressPeriod = ProgressPeriod.DAY
    date_basis: Literal["synthetic", "conversation"] = "synthetic"
    metric_basis: MetricBasis = "pass-rate"


@dataclass(frozen=True)
class ManagerProgressOutput:
    agent_id: str | None
    window: ProgressWindow
    comparisons: tuple[CategoryComparison, ...]
    metric_basis: MetricBasis


class AgentProgressInputBoundary(Protocol):
    async def progress(
        self, user: CurrentUser, selection: ProgressInput
    ) -> ProgressOutput: ...
    async def topics(self, user: CurrentUser) -> tuple[TopicOption, ...]: ...


class ManagerProgressInputBoundary(Protocol):
    async def progress(
        self, user: CurrentUser, dates: DateRange, agent_id: str | None
    ) -> ManagerProgressOutput: ...

    async def agents(self, user: CurrentUser) -> tuple[AgentOption, ...]: ...


def _daily_window(dates: DateRange, records: WindowRecords) -> ProgressWindow:
    counts_by_day_category: dict[tuple[date, FindingCategory], ResultCounts] = {}
    for row in records.trends:
        key = (row.period_start, row.category)
        counts_by_day_category[key] = (
            counts_by_day_category.get(key, NO_RESULTS) + row.counts
        )

    calls_by_day: Counter[date] = Counter()
    for row in records.calls:
        calls_by_day[row.period_start] += row.count

    scores_by_day_category: defaultdict[tuple[date, FindingCategory], list[float]] = (
        defaultdict(list)
    )
    for call in records.scored_conversations:
        calls_by_day[call.day] += 1
        for category, score in call.scores:
            scores_by_day_category[call.day, category].append(score)

    points = []
    for item in periods_in(dates, ProgressPeriod.DAY):
        criteria = tuple(
            CriterionResult(
                category,
                counts_by_day_category.get((item.bucket, category), NO_RESULTS),
                tuple(scores_by_day_category.get((item.bucket, category), ())),
            )
            for category in FindingCategory
        )
        points.append(
            ProgressPoint(
                item.first,
                item.last,
                calls_by_day[item.bucket],
                criteria,
                sum((result.counts for result in criteria), NO_RESULTS),
            )
        )
    return ProgressWindow(
        dates, sum(point.call_count for point in points), tuple(points)
    )


def _comparisons(window: ProgressWindow) -> tuple[CategoryComparison, ...]:
    first: dict[FindingCategory, AssessedDay] = {}
    last: dict[FindingCategory, AssessedDay] = {}
    for point in window.points:
        for result in point.criteria:
            if result.value is None:
                continue
            day = AssessedDay(point.start, result)
            first.setdefault(result.category, day)
            last[result.category] = day
    return tuple(
        CategoryComparison(category, first.get(category), last.get(category))
        for category in FindingCategory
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
        return ProgressOutput(
            records.agent_id,
            records.agent_name,
            records.topic,
            window,
            _comparisons(window),
            date_basis="synthetic"
            if selection.topic_id is not None
            else "conversation",
            metric_basis=records.metric_basis,
        )


class ManagerProgressInteractor:
    def __init__(self, data_access: ManagerProgressDataAccess):
        self._data_access = data_access

    @staticmethod
    def _require_reviewer(user: CurrentUser) -> None:
        if not user.has(Permission.FEEDBACK_REVIEW):
            raise PermissionError("Only feedback reviewers can read team progress.")

    async def agents(self, user: CurrentUser) -> tuple[AgentOption, ...]:
        self._require_reviewer(user)
        return await self._data_access.list_agents(user)

    async def progress(
        self, user: CurrentUser, dates: DateRange, agent_id: str | None
    ) -> ManagerProgressOutput:
        self._require_reviewer(user)
        ProgressInput(dates).validate()
        records, metric = await self._data_access.read_team_progress(
            user, dates, agent_id
        )
        window = _daily_window(dates, records)
        return ManagerProgressOutput(agent_id, window, _comparisons(window), metric)
