from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.knowledge import require_approver
from backend.entities.knowledge_import import CONFLICT_STATUSES
from backend.entities.results import ResolutionStatus
from backend.frameworks.data_access.knowledge_health import settle_topic_dispute
from backend.frameworks.database.models import (
    DraftStatus,
    EntryStatus,
    KnowledgeConflict,
    KnowledgeDraft,
    KnowledgeDraftEntryMatch,
    KnowledgeEntry,
    KnowledgeReview,
    OrganizationMembership,
    ReviewAction,
    Topic,
)


async def approve_draft(
    session: AsyncSession,
    draft: KnowledgeDraft,
    membership: OrganizationMembership,
    *,
    automatic: bool = False,
) -> KnowledgeEntry:
    """Approve a draft through a Manager membership in the same organization."""
    require_approver(
        membership.can_approve_knowledge,
        membership.organization_id,
        draft.organization_id,
    )

    review = KnowledgeReview(
        organization_id=draft.organization_id,
        draft=draft,
        reviewer_membership=None if automatic else membership,
        initiated_by_membership_id=membership.id if automatic else None,
        action=ReviewAction.APPROVED,
    )
    entry = KnowledgeEntry(
        organization_id=draft.organization_id,
        topic=draft.topic,
        answer_text=draft.answer_text,
        embedding=draft.embedding,
        approved_review=review,
    )
    draft.status = DraftStatus.APPROVED
    session.add(entry)
    await session.flush()
    return entry


def open_conflict(draft):
    return (
        select(KnowledgeConflict.id)
        .where(
            KnowledgeConflict.organization_id == draft.organization_id,
            KnowledgeConflict.lifecycle_status == ResolutionStatus.OPEN,
            KnowledgeConflict.status.in_(CONFLICT_STATUSES),
            (KnowledgeConflict.draft_id == draft.id)
            | (KnowledgeConflict.other_draft_id == draft.id),
        )
        .exists()
    )


async def withdraw_entries(
    session: AsyncSession, draft: KnowledgeDraft, now: datetime
) -> list[int]:
    """Take the draft's published entries out of use and clear what pointed at them."""
    withdrawn = list(
        await session.scalars(
            update(KnowledgeEntry)
            .where(
                KnowledgeEntry.organization_id == draft.organization_id,
                KnowledgeEntry.status != EntryStatus.WITHDRAWN,
                KnowledgeEntry.approved_review_id.in_(
                    select(KnowledgeReview.id).where(
                        KnowledgeReview.organization_id == draft.organization_id,
                        KnowledgeReview.draft_id == draft.id,
                    )
                ),
            )
            .values(status=EntryStatus.WITHDRAWN)
            .returning(KnowledgeEntry.id)
        )
    )
    if withdrawn:
        await resolve_conflicts(
            session,
            draft.organization_id,
            KnowledgeConflict.other_entry_id.in_(withdrawn),
            now,
        )
        await session.execute(
            delete(KnowledgeDraftEntryMatch).where(
                KnowledgeDraftEntryMatch.organization_id == draft.organization_id,
                KnowledgeDraftEntryMatch.entry_id.in_(withdrawn),
            )
        )
    return withdrawn


async def resolve_conflicts(
    session: AsyncSession, organization_id: int, condition, now: datetime
) -> None:
    """Close the open conflicts matching `condition` and settle their topics."""
    resolved_drafts = set(
        await session.scalars(
            update(KnowledgeConflict)
            .where(
                KnowledgeConflict.organization_id == organization_id,
                KnowledgeConflict.lifecycle_status == ResolutionStatus.OPEN,
                condition,
            )
            .values(lifecycle_status=ResolutionStatus.RESOLVED, resolved_at=now)
            .returning(KnowledgeConflict.draft_id)
        )
    )
    # The same rule as resolving a conflict by hand: a topic stops being
    # disputed once its last open conflict is resolved.
    for topic in await session.scalars(
        select(Topic).where(
            Topic.organization_id == organization_id,
            Topic.id.in_(
                select(KnowledgeDraft.topic_id).where(
                    KnowledgeDraft.organization_id == organization_id,
                    KnowledgeDraft.id.in_(resolved_drafts),
                )
            ),
        )
    ):
        await settle_topic_dispute(session, topic)
