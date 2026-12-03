"""Progress over time, for an Agent and for a Manager looking at one Agent."""

from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from backend.entities.progress import DateRange, ProgressPeriod, periods_in
from backend.errors import ProviderUnavailableError, RecordNotFoundError
from backend.frameworks.http.conversations import AgentDep
from backend.frameworks.http.dependencies import ProvidersDep
from backend.frameworks.http.reviews import ReviewerDep
from backend.interface_adapters.ports import ProgressProvider, Providers
from backend.interface_adapters.presenters.progress import (
    present_timeline,
    present_topic,
)
from backend.schemas.progress import AgentProgress, ProgressTimeline, ProgressTopic
from backend.use_cases.progress import AgentProgressInputBoundary, ProgressInput

router = APIRouter()


@dataclass(frozen=True)
class ProgressQuery:
    dates: DateRange
    period: ProgressPeriod


def progress_query(
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
    period: ProgressPeriod = ProgressPeriod.WEEK,
) -> ProgressQuery:
    """``from`` and ``to`` are inclusive dates; ``period`` is day, week or month."""
    try:
        dates = DateRange(start, end)
        # Rejects ranges with too many periods before anything is queried.
        periods_in(dates, period)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return ProgressQuery(dates, period)


ProgressQueryDep = Annotated[ProgressQuery, Depends(progress_query)]


class TimelineQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: date = Field(alias="from")
    end: date = Field(alias="to")
    topic_id: PositiveInt | None = Field(default=None, alias="topicId")


def get_agent_progress(request: Request) -> AgentProgressInputBoundary:
    progress = request.app.state.agent_progress
    if progress is None:
        raise ProviderUnavailableError("no Agent timeline provider configured")
    return progress


TimelineDep = Annotated[AgentProgressInputBoundary, Depends(get_agent_progress)]


def progress_provider(providers: Providers) -> ProgressProvider:
    # Progress needs the database; the fixtures have no dated results.
    if providers.progress is None:
        raise ProviderUnavailableError("no progress provider configured")
    return providers.progress


@router.get("/api/agent/progress/topics", response_model=list[ProgressTopic])
async def own_progress_topics(
    user: AgentDep, progress: TimelineDep
) -> list[ProgressTopic]:
    """List topic options in the Agent's organization."""
    try:
        topics = await progress.topics(user)
    except RecordNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    return [present_topic(topic) for topic in topics]


@router.get("/api/agent/progress/timeline", response_model=ProgressTimeline)
async def own_progress_timeline(
    user: AgentDep, progress: TimelineDep, query: Annotated[TimelineQuery, Query()]
) -> ProgressTimeline:
    """Return daily results and comparisons for the Agent's inclusive date range."""
    try:
        selection = ProgressInput(DateRange(query.start, query.end), query.topic_id)
        output = await progress.progress(user, selection)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    except RecordNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    return present_timeline(output)


@router.get("/api/agent/progress", response_model=AgentProgress)
async def own_progress(
    query: ProgressQueryDep, user: AgentDep, providers: ProvidersDep
) -> AgentProgress:
    """The requester's own results over time, one point per period.

    There is no agent ID to choose: an agent can only ever see their own.
    """
    progress = await progress_provider(providers).for_agent(
        user.organization_id, user.user_id, query.dates, query.period
    )
    if progress is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    return progress


@router.get("/api/manager/agents/{agent_id}/progress", response_model=AgentProgress)
async def agent_progress(
    agent_id: str, query: ProgressQueryDep, user: ReviewerDep, providers: ProvidersDep
) -> AgentProgress:
    """Any agent's results over time, inside the Manager's own organization.

    ``agent_id`` is the ``agentId`` shown in the review queue. Unknown agents
    and other organizations' agents get the same 404.
    """
    progress = await progress_provider(providers).for_manager(
        user.organization_id, user.user_id, agent_id, query.dates, query.period
    )
    if progress is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    return progress
