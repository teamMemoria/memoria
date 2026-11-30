from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.knowledge import require_approver
from backend.entities.knowledge_import import CONFLICT_STATUSES
from backend.entities.results import ResolutionStatus
from backend.frameworks.database.models import (
    DraftStatus,
    KnowledgeConflict,
    KnowledgeDraft,
    KnowledgeEntry,
    KnowledgeReview,
    OrganizationMembership,
    ReviewAction,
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
