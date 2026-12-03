"""Membership and transaction adapter for Agent and Manager progress snapshots."""

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.identity import CurrentUser, Permission
from backend.entities.progress import DateRange, DateWindow, ProgressPeriod
from backend.entities.results import CATEGORY_FOR_CRITERION
from backend.errors import RecordNotFoundError
from backend.frameworks.data_access.database import (
    SessionFactory,
    agent_identity,
    current_user_for,
    load_membership,
    unavailable_on_database_error,
)
from backend.frameworks.data_access.reviews import agent_identities
from backend.frameworks.database.models import OrganizationMembership, UserRole
from backend.frameworks.demo_scorecards import DemoScorecards
from backend.use_cases.progress import (
    AgentOption,
    FindingTrend,
    MetricBasis,
    PeriodCallCount,
    ProgressInput,
    ProgressRecords,
    ScoredConversation,
    TopicOption,
    WindowRecords,
)


class ProgressQueryReader(Protocol):
    """Scoped SQL operations that return neutral count records.

    period_start is the UTC calendar bucket as a date, before clipping to the
    selection. The organization is always required, with an optional agent
    scope for managers.
    """

    async def get_agent_performance_trends(
        self,
        session: AsyncSession,
        *,
        organization_id: int,
        agent_id: int | None,
        window: DateWindow,
        period: ProgressPeriod,
        topic_id: int | None,
    ) -> Sequence[FindingTrend]: ...

    async def get_agent_conversation_counts(
        self,
        session: AsyncSession,
        *,
        organization_id: int,
        agent_id: int | None,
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


async def _reviewer(session: AsyncSession, user: CurrentUser) -> OrganizationMembership:
    membership = await load_membership(session, user.organization_id, user.user_id)
    if membership is None or not current_user_for(membership).has(
        Permission.FEEDBACK_REVIEW
    ):
        raise RecordNotFoundError("Reviewer membership not found")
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
        organization_id: int,
        agent_id: int | None,
        window: DateWindow,
        topic_id: int | None = None,
    ) -> WindowRecords:
        scope = {
            "organization_id": organization_id,
            "agent_id": agent_id,
            "window": window,
            "period": ProgressPeriod.DAY,
            "topic_id": topic_id,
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
                    session,
                    membership.organization_id,
                    membership.agent_id,
                    selection.dates.window(),
                    selection.topic_id,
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

    @unavailable_on_database_error
    async def read_team_progress(
        self, user: CurrentUser, dates: DateRange, agent_id: str | None
    ) -> tuple[WindowRecords, MetricBasis]:
        async with self._sessions() as session:
            await _snapshot(session)
            organization_id = (await _reviewer(session, user)).organization_id
            archive = self._archive
            agents = (
                await agent_identities(session, organization_id)
                if agent_id is not None or archive is not None
                else {}
            )
            agent_key = None
            if agent_id is not None:
                agent_key = next(
                    (key for key, agent in agents.items() if agent.id == agent_id),
                    None,
                )
                if agent_key is None or (
                    archive is not None and not archive.counts[agents[agent_key].name]
                ):
                    raise RecordNotFoundError("Agent not found")

            if archive is None:
                records = await self._window(
                    session, organization_id, agent_key, dates.window()
                )
                return records, "pass-rate"

            calls = []
            for key, agent in agents.items():
                if agent_key is not None and key != agent_key:
                    continue
                records = await self._archived_window(
                    session, organization_id, key, agent.name, archive
                )
                calls.extend(records.scored_conversations)
            return WindowRecords(scored_conversations=tuple(calls)), "score"

    @unavailable_on_database_error
    async def list_agents(self, user: CurrentUser) -> tuple[AgentOption, ...]:
        async with self._sessions() as session:
            await _snapshot(session)
            organization_id = (await _reviewer(session, user)).organization_id
            agents = await agent_identities(session, organization_id)
            return tuple(
                AgentOption(agent.id, agent.name)
                for agent in sorted(
                    agents.values(), key=lambda agent: (agent.name.casefold(), agent.id)
                )
                if self._archive is None or self._archive.counts[agent.name]
            )
