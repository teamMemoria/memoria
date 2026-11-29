"""Organization-scoped knowledge health queries and explicit reviewer actions."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import DateTime, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.knowledge import require_approver
from backend.entities.knowledge_health import (
    DEFAULT_LIMITS,
    HealthLimits,
    recent_calls_since,
    require_open_conflict,
    stale_before,
    still_disputed,
)
from backend.entities.results import ResolutionStatus
from backend.frameworks.data_access.knowledge_import import IMPORT_LOCK
from backend.frameworks.database.models import (
    Conversation,
    DraftStatus,
    EntryStatus,
    KnowledgeConflict,
    KnowledgeDraft,
    KnowledgeEntry,
    KnowledgeReview,
    OrganizationMembership,
    Topic,
    knowledge_draft_conversations,
)


@dataclass(frozen=True)
class SupportedConflict:
    conflict_id: int
    draft_id: int
    entry_id: int
    recent_calls: int
    threshold: int


async def find_supported_conflicts(
    session: AsyncSession,
    *,
    organization_id: int,
    now: datetime,
    limits: HealthLimits = DEFAULT_LIMITS,
) -> list[SupportedConflict]:
    """Report stored disagreements backed by enough distinct recent calls.

    The pipeline/reviewer supplies the disagreement link; different answer text
    alone is not evidence of a contradiction. This query never opens a dispute.
    """
    call_time = func.coalesce(
        Conversation.synthetic_started_at,
        cast(Conversation.conversation_date, DateTime(timezone=True)),
    )
    support = (
        select(func.count(func.distinct(Conversation.id)))
        .select_from(knowledge_draft_conversations)
        .join(
            Conversation,
            (Conversation.id == knowledge_draft_conversations.c.conversation_id)
            & (
                Conversation.organization_id
                == knowledge_draft_conversations.c.organization_id
            ),
        )
        .where(
            knowledge_draft_conversations.c.draft_id == KnowledgeDraft.id,
            knowledge_draft_conversations.c.organization_id == organization_id,
            call_time >= recent_calls_since(now, limits),
            call_time <= now,
        )
        .correlate(KnowledgeDraft)
        .scalar_subquery()
    )
    statement = (
        select(KnowledgeConflict.id, KnowledgeDraft.id, KnowledgeEntry.id, support)
        .select_from(KnowledgeConflict)
        .join(
            KnowledgeDraft,
            (KnowledgeDraft.id == KnowledgeConflict.draft_id)
            & (KnowledgeDraft.organization_id == KnowledgeConflict.organization_id),
        )
        .join(
            KnowledgeEntry,
            (KnowledgeEntry.id == KnowledgeConflict.other_entry_id)
            & (KnowledgeEntry.organization_id == KnowledgeConflict.organization_id),
        )
        .where(
            KnowledgeConflict.organization_id == organization_id,
            KnowledgeConflict.lifecycle_status == ResolutionStatus.OPEN,
            KnowledgeDraft.status == DraftStatus.PENDING,
            KnowledgeEntry.status == EntryStatus.APPROVED,
            KnowledgeDraft.topic_id == KnowledgeEntry.topic_id,
            support >= limits.conflict_threshold,
        )
        .order_by(KnowledgeConflict.id)
    )
    return [
        SupportedConflict(*row, limits.conflict_threshold)
        for row in (await session.execute(statement)).all()
    ]


async def find_stale_entries(
    session: AsyncSession,
    *,
    organization_id: int,
    now: datetime,
    limits: HealthLimits = DEFAULT_LIMITS,
) -> list[KnowledgeEntry]:
    """Unconfirmed entries age from approval, confirmed ones from confirmation."""
    return list(
        await session.scalars(
            select(KnowledgeEntry)
            .join(KnowledgeEntry.approved_review)
            .where(
                KnowledgeEntry.organization_id == organization_id,
                KnowledgeEntry.status == EntryStatus.APPROVED,
                func.coalesce(
                    KnowledgeEntry.last_confirmed_at, KnowledgeReview.reviewed_at
                )
                < stale_before(now, limits),
            )
            .order_by(KnowledgeEntry.id)
        )
    )


async def _lock_for_review(session, membership):
    # Share the import/approval lock so a disappearing pipeline conflict cannot
    # race a reviewer's dispute action.
    if not membership.can_approve_knowledge:
        raise PermissionError("Manager role required for knowledge approval")
    await session.execute(
        select(func.pg_advisory_xact_lock(IMPORT_LOCK, membership.organization_id))
    )


async def _open_conflicts(session, organization_id, topic_id) -> int:
    return await session.scalar(
        select(func.count(KnowledgeConflict.id))
        .join(KnowledgeDraft, KnowledgeDraft.id == KnowledgeConflict.draft_id)
        .where(
            KnowledgeConflict.organization_id == organization_id,
            KnowledgeConflict.lifecycle_status == ResolutionStatus.OPEN,
            KnowledgeDraft.topic_id == topic_id,
        )
    )


async def settle_topic_dispute(session, topic: Topic) -> None:
    """Clear a topic's dispute once it has no open conflict left."""
    if topic.disputed and not still_disputed(
        await _open_conflicts(session, topic.organization_id, topic.id)
    ):
        topic.disputed = False
        await session.flush()


async def _review_topic(session, membership, topic_id):
    await _lock_for_review(session, membership)
    topic = await session.scalar(
        select(Topic)
        .where(
            Topic.id == topic_id, Topic.organization_id == membership.organization_id
        )
        .with_for_update()
    )
    if topic is None:
        raise ValueError("Topic not found in reviewer's organization")
    require_approver(
        membership.can_approve_knowledge,
        membership.organization_id,
        topic.organization_id,
    )
    return topic


async def mark_topic_disputed(
    session: AsyncSession,
    membership: OrganizationMembership,
    *,
    topic_id: int,
) -> Topic:
    """Explicit reviewer action: pause scoring for a topic with an open conflict."""
    topic = await _review_topic(session, membership, topic_id)
    require_open_conflict(
        await _open_conflicts(session, membership.organization_id, topic_id) > 0
    )
    topic.disputed = True
    await session.flush()
    return topic


async def resolve_knowledge_conflict(
    session: AsyncSession,
    membership: OrganizationMembership,
    *,
    conflict_id: int,
    now: datetime,
) -> KnowledgeConflict:
    await _lock_for_review(session, membership)
    conflict = await session.scalar(
        select(KnowledgeConflict)
        .where(
            KnowledgeConflict.id == conflict_id,
            KnowledgeConflict.organization_id == membership.organization_id,
        )
        .with_for_update()
    )
    if conflict is None:
        raise ValueError("Conflict not found in reviewer's organization")
    draft = await session.get(KnowledgeDraft, conflict.draft_id)
    topic = await _review_topic(session, membership, draft.topic_id)
    if conflict.lifecycle_status == ResolutionStatus.OPEN:
        conflict.lifecycle_status = ResolutionStatus.RESOLVED
        conflict.resolved_at = now
        conflict.updated_at = now
        await session.flush()
    await settle_topic_dispute(session, topic)
    return conflict
