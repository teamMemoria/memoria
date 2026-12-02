"""Progress over time, for an Agent and for a Manager looking at one Agent.

The Agent's daily topic timeline (#168) also lives here. Its routes only
translate: the use case owns the daily counts and first-to-last change.
"""

from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.entities.progress import DateRange, ProgressPeriod, periods_in
from backend.errors import ProviderUnavailableError, RecordNotFoundError
from backend.frameworks.http.conversations import AgentDep
from backend.frameworks.http.dependencies import AgentProgressDep, ProvidersDep
from backend.frameworks.http.reviews import ReviewerDep
from backend.interface_adapters.ports import ProgressProvider, Providers
from backend.interface_adapters.presenters.progress import (
    present_timeline,
    present_topics,
)
from backend.schemas.progress import AgentProgress, ProgressTimeline, ProgressTopic
from backend.use_cases.progress import ProgressInput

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


def timeline_query(
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
    topic_id: Annotated[int, Query(alias="topicId", gt=0)],
) -> ProgressInput:
    """All three are required. ``from`` and ``to`` are inclusive UTC dates."""
    try:
        selection = ProgressInput(DateRange(start, end), topic_id)
        # The use case's own input rules, checked before anything is read.
        selection.validate()
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from None
    return selection


TimelineQueryDep = Annotated[ProgressInput, Depends(timeline_query)]


def progress_provider(providers: Providers) -> ProgressProvider:
    # Progress needs the database; the fixtures have no dated results.
    if providers.progress is None:
        raise ProviderUnavailableError("no progress provider configured")
    return providers.progress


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


@router.get("/api/agent/progress/topics", response_model=list[ProgressTopic])
async def own_progress_topics(
    user: AgentDep, agent_progress: AgentProgressDep
) -> list[ProgressTopic]:
    """Every topic in the requester's organization, for the timeline's topic picker.

    Topics with no calls are still listed: choosing one shows an empty timeline.
    """
    try:
        topics = await agent_progress.topics(user)
    except RecordNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found") from None
    except PermissionError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from None
    return present_topics(topics)


@router.get("/api/agent/progress/timeline", response_model=ProgressTimeline)
async def own_progress_timeline(
    selection: TimelineQueryDep, user: AgentDep, agent_progress: AgentProgressDep
) -> ProgressTimeline:
    """The requester's daily results for one topic, and each criterion's change.

    There is no agent ID to choose. A topic outside the requester's organization
    is the same 404 as a topic that does not exist.
    """
    try:
        output = await agent_progress.progress(user, selection)
    except RecordNotFoundError as error:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from None
    except PermissionError as error:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(error)) from None
    return present_timeline(output)
