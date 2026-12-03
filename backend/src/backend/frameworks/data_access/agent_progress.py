"""Membership and transaction adapter for the Agent daily progress persistence port.

The required query reader is implemented by #222. It is injected explicitly:
this adapter never falls back to the older queries lacking organization/topic
scope. #223 assembles this adapter and the interactor at the composition root.
"""

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.identity import CurrentUser
from backend.entities.progress import DateWindow, ProgressPeriod
from backend.entities.results import CATEGORY_FOR_CRITERION
from backend.errors import RecordNotFoundError
from backend.frameworks.data_access.database import (
    SessionFactory,
    agent_identity,
    load_membership,
    unavailable_on_database_error,
)
from backend.frameworks.database.models import OrganizationMembership, UserRole
from backend.frameworks.demo_scorecards import DemoScorecards
from backend.use_cases.progress import (
    FindingTrend,
    PeriodCallCount,
    ProgressInput,
    ProgressRecords,
    ScoredConversation,
    TopicOption,
    WindowRecords,
)


class ProgressQueryReader(Protocol):
    """Scoped SQL operations needed from #222; return only neutral count records.

    period_start is the UTC calendar bucket as a date, before clipping to the
    selection. Counts include no other organizations, Agents or topics. The
    query module can implement this protocol directly (functions as attributes).
    """

    async def get_agent_performance_trends(
        self,
        session: AsyncSession,
        *,
        organization_id: int,
        agent_id: int,
        window: DateWindow,
        period: ProgressPeriod,
        topic_id: int | None,
    ) -> Sequence[FindingTrend]: ...

    async def get_agent_conversation_counts(
        self,
        session: AsyncSession,
        *,
        organization_id: int,
        agent_id: int,
        window: DateWindow,
        period: ProgressPeriod,
        topic_id: int | None,
    ) -> Sequence[PeriodCallCount]: ...

    async def get_agent_archived_call_dates(
        self,
        session: AsyncSession,
        *,
        organization_id: int,
        agent_id: int,
        source_ids: tuple[str, ...],
    ) -> Sequence[tuple[str, date | None, date | None]]: ...

    async def list_organization_topics(
        self,
        session: AsyncSession,
        *,
        organization_id: int,
    ) -> Sequence[TopicOption]: ...


async def _member(session: AsyncSession, user: CurrentUser) -> OrganizationMembership:
    membership = await load_membership(session, user.organization_id, user.user_id)
    if membership is None or membership.role is not UserRole.AGENT:
        raise RecordNotFoundError("Agent membership not found")
    return membership


async def _snapshot(session: AsyncSession) -> None:
    # First connection acquisition, before membership or topic reads. All reads
    # in this session see the same snapshot, even if a scorer commits meanwhile.
    await session.connection(
        execution_options={
            "isolation_level": "REPEATABLE READ",
            "postgresql_readonly": True,
        }
    )


class DatabaseAgentProgressDataAccess:
    def __init__(
        self,
        sessions: SessionFactory,
        queries: ProgressQueryReader,
        archive: DemoScorecards | None = None,
    ):
        self._sessions = sessions
        self._queries = queries
        self._archive = archive

    async def _window(
        self,
        session: AsyncSession,
        membership: OrganizationMembership,
        window: DateWindow,
        selection: ProgressInput,
    ) -> WindowRecords:
        scope = {
            "organization_id": membership.organization_id,
            "agent_id": membership.agent_id,
            "window": window,
            "period": ProgressPeriod.DAY,
            "topic_id": selection.topic_id,
        }
        trends = await self._queries.get_agent_performance_trends(session, **scope)
        calls = await self._queries.get_agent_conversation_counts(session, **scope)
        return WindowRecords(tuple(trends), tuple(calls))

    async def _archived_window(
        self,
        session: AsyncSession,
        organization_id: int,
        agent_id: int,
        agent_name: str,
        archive: DemoScorecards,
    ) -> WindowRecords:
        cards = archive.cards_for_agent(agent_name)
        if not cards:
            return WindowRecords()
        dates = await self._queries.get_agent_archived_call_dates(
            session,
            organization_id=organization_id,
            agent_id=agent_id,
            source_ids=tuple(cards),
        )
        calls = []
        for source_id, recorded, generated in dates:
            card = cards[source_id]
            day = recorded or (
                date.fromisoformat(card.date) if card.date else generated
            )
            if day is None:
                continue
            scores = tuple(
                (CATEGORY_FOR_CRITERION[criterion.id], criterion.scoring.score)
                for criterion in card.criteria
                if criterion.scoring is not None and criterion.scoring.score is not None
            )
            calls.append(ScoredConversation(day, scores))
        return WindowRecords(scored_conversations=tuple(calls))

    @unavailable_on_database_error
    async def read_progress(
        self, user: CurrentUser, selection: ProgressInput
    ) -> ProgressRecords:
        async with self._sessions() as session:
            await _snapshot(session)
            membership = await _member(session, user)
            topic = None
            if selection.topic_id is not None:
                topics = await self._queries.list_organization_topics(
                    session, organization_id=membership.organization_id
                )
                topic = next(
                    (item for item in topics if item.id == selection.topic_id), None
                )
                if topic is None:
                    raise RecordNotFoundError("Topic not found")
            identity = agent_identity(membership)
            archive = self._archive if selection.topic_id is None else None
            metric = "score" if archive is not None else "pass-rate"
            if membership.agent_id is None:
                return ProgressRecords(
                    identity.id, identity.name, topic, WindowRecords(), metric
                )
            if archive is not None:
                window = await self._archived_window(
                    session,
                    membership.organization_id,
                    membership.agent_id,
                    identity.name,
                    archive,
                )
            else:
                window = await self._window(
                    session, membership, selection.dates.window(), selection
                )
            return ProgressRecords(identity.id, identity.name, topic, window, metric)

    @unavailable_on_database_error
    async def list_topics(self, user: CurrentUser) -> tuple[TopicOption, ...]:
        async with self._sessions() as session:
            await _snapshot(session)
            membership = await _member(session, user)
            return tuple(
                await self._queries.list_organization_topics(
                    session, organization_id=membership.organization_id
                )
            )
