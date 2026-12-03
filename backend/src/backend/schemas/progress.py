from datetime import date
from typing import Literal

from pydantic import Field

from backend.schemas.base import ApiModel
from backend.schemas.call_review import CriterionId


class ResultCounts(ApiModel):
    """How many findings had each result."""

    meets_criteria: int
    needs_review: int
    cannot_assess: int


class CriterionProgress(ApiModel):
    id: CriterionId
    title: str
    counts: ResultCounts


class ProgressPoint(ApiModel):
    """One day, week or month of an agent's results.

    ``start`` and ``end`` are inclusive and clipped to the requested range.
    ``has_results`` is false when nothing in the period could be scored (no
    calls, or only unassessed or cannot-assess findings). Such a period is a
    gap in the data, not a poor result.
    """

    start: date
    end: date
    call_count: int
    has_results: bool
    overall: ResultCounts
    criteria: list[CriterionProgress]


class AgentProgress(ApiModel):
    agent_id: str
    agent_name: str
    period: Literal["day", "week", "month"]
    from_: date = Field(alias="from")
    to: date
    points: list[ProgressPoint]


class ProgressTopic(ApiModel):
    id: int
    name: str
    source_dataset: str


class TimelineCriterion(CriterionProgress):
    assessed: int
    pass_rate: float | None
    average_score: float | None = Field(
        default=None, exclude_if=lambda score: score is None
    )
    scored_calls: int | None = Field(
        default=None, exclude_if=lambda count: count is None
    )


class TimelinePoint(ProgressPoint):
    criteria: list[TimelineCriterion]


class TimelineWindow(ApiModel):
    from_: date = Field(alias="from")
    to: date
    call_count: int
    points: list[TimelinePoint]


class TimelineEndpoint(ApiModel):
    date: date
    result: TimelineCriterion


class TimelineComparison(ApiModel):
    id: CriterionId
    title: str
    first: TimelineEndpoint | None
    last: TimelineEndpoint | None
    pass_rate_change_pp: float | None
    score_change_pp: float | None = Field(
        default=None, exclude_if=lambda change: change is None
    )


class DailyTimeline(ApiModel):
    period: Literal["day"]
    metric_basis: Literal["pass-rate", "score"]
    window: TimelineWindow
    comparisons: list[TimelineComparison]


class ProgressTimeline(DailyTimeline):
    agent_id: str
    agent_name: str
    topic: ProgressTopic | None
    date_basis: Literal["synthetic", "conversation"]


class ManagerProgressTimeline(DailyTimeline):
    agent_id: str | None
    date_basis: Literal["conversation"] = "conversation"


class ProgressAgent(ApiModel):
    id: str
    name: str
