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
    """A topic an agent can pick. Names can repeat across datasets; IDs cannot."""

    id: int
    name: str
    source_dataset: str


class TimelineCriterion(ApiModel):
    """One criterion's findings for a day.

    ``assessed`` counts only ``meetsCriteria`` and ``needsReview``. ``pass_rate``
    is a fraction from 0 to 1, or null when nothing was assessed (never 0).
    """

    id: CriterionId
    title: str
    counts: ResultCounts
    assessed: int
    pass_rate: float | None = Field(ge=0, le=1)


class TimelinePoint(ApiModel):
    """One UTC day of the timeline. ``start`` and ``end`` are the same date."""

    start: date
    end: date
    call_count: int
    has_results: bool
    overall: ResultCounts
    criteria: list[TimelineCriterion]


class TimelineWindow(ApiModel):
    """The chosen dates, with one point for every day, empty days included."""

    from_: date = Field(alias="from")
    to: date
    call_count: int
    points: list[TimelinePoint]


class ProgressEndpoint(ApiModel):
    """The first or last day a criterion had assessed findings."""

    day: date = Field(alias="date")
    result: TimelineCriterion


class CriterionComparison(ApiModel):
    """A criterion's change from its first to its last assessed day.

    ``first`` and ``last`` are null with no assessed days, and equal with one.
    ``pass_rate_change_pp`` is in percentage points, and null unless there are
    two different assessed days.
    """

    id: CriterionId
    title: str
    first: ProgressEndpoint | None
    last: ProgressEndpoint | None
    pass_rate_change_pp: float | None


class ProgressTimeline(ApiModel):
    """An agent's daily results for one topic. Matches ``frontend/src/types/progress.ts``."""

    agent_id: str
    agent_name: str
    topic: ProgressTopic
    period: Literal["day"]
    date_basis: Literal["synthetic"]
    window: TimelineWindow
    comparisons: list[CriterionComparison]
