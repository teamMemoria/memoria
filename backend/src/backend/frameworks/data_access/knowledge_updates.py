"""Answers an import replaced because the calls changed.

The import publishes the new answer itself. This takes the old one out of use
and opens a KnowledgeUpdate, so a Manager can see the change and revert it.
"""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from backend.frameworks.data_access.clock import utc_now
from backend.frameworks.data_access.knowledge_approval import (
    resolve_conflicts,
    withdraw_entries,
)
from backend.frameworks.database.models import (
    DraftStatus,
    KnowledgeConflict,
    KnowledgeDraft,
    KnowledgeReview,
    KnowledgeUpdate,
    OrganizationMembership,
    ReviewAction,
)


def _day(moment: datetime) -> str:
    return f"{moment:%b} {moment.day}, {moment.year}"


async def replace_answers(
    session: AsyncSession,
    membership: OrganizationMembership,
    draft: KnowledgeDraft,
    replaced: list[KnowledgeDraft],
    changed_at: datetime,
    agreement: tuple[int, int],
) -> None:
    """Retire the answers `draft` replaced and flag the change for a Manager.

    `membership` is the Manager who ran the import, recorded as the initiator
    of the System's rejection just like for automatic approvals.
    """
    now = utc_now()
    support, total = agreement
    for old in replaced:
        await withdraw_entries(session, old, now)
        await resolve_conflicts(
            session,
            old.organization_id,
            (KnowledgeConflict.draft_id == old.id)
            | (KnowledgeConflict.other_draft_id == old.id),
            now,
        )
        old.status = DraftStatus.REJECTED
        old.updated_at = now
        session.add(
            KnowledgeReview(
                organization_id=old.organization_id,
                draft=old,
                initiated_by_membership_id=membership.id,
                action=ReviewAction.REJECTED,
                note=(
                    f"Replaced automatically: since {_day(changed_at)}, "
                    f"{support} of {total} calls give a different answer."
                ),
            )
        )
        session.add(
            KnowledgeUpdate(
                organization_id=draft.organization_id,
                draft_id=draft.id,
                replaced_draft_id=old.id,
                calls_changed_at=changed_at,
                support=support,
                total=total,
            )
        )
