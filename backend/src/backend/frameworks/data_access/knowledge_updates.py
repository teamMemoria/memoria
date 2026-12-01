"""Answers an import replaced because the calls changed.

The import publishes the new answer itself. replace_answers takes the old one
out of use and opens a KnowledgeUpdate. UpdateReview is a Manager keeping the
change or reverting it.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.frameworks.data_access.clock import utc_now
from backend.frameworks.data_access.knowledge_approval import (
    approve_draft,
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
    UpdateStatus,
)
from backend.interface_adapters.presenters.knowledge_review import draft_version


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


class UpdateReview:
    """A Manager's review of the open updates on one approved draft.

    Made under the same locks as other knowledge decisions.
    """

    def __init__(self, session, draft, membership, updates: list[KnowledgeUpdate]):
        self.session, self.draft, self.membership = session, draft, membership
        self.updates = updates

    @classmethod
    async def load(cls, session, draft, membership) -> "UpdateReview":
        updates = await session.scalars(
            select(KnowledgeUpdate)
            .where(
                KnowledgeUpdate.organization_id == draft.organization_id,
                KnowledgeUpdate.draft_id == draft.id,
                KnowledgeUpdate.status == UpdateStatus.OPEN,
            )
            .order_by(KnowledgeUpdate.id)
            .with_for_update()
        )
        return cls(session, draft, membership, list(updates))

    def update_state(self) -> tuple[bool, bool, str]:
        return (
            bool(self.updates),
            self.draft.status is DraftStatus.APPROVED,
            draft_version(self.draft),
        )

    async def keep(self) -> None:
        self._close(UpdateStatus.KEPT, utc_now())

    async def revert(self) -> None:
        """Take the new answer out of use and bring back the ones it replaced.

        The new answer is rejected by the Manager, so later imports leave it
        alone and the revert sticks.
        """
        session, draft, membership = self.session, self.draft, self.membership
        now = utc_now()
        await withdraw_entries(session, draft, now)
        draft.status = DraftStatus.REJECTED
        draft.updated_at = now
        session.add(
            KnowledgeReview(
                organization_id=draft.organization_id,
                draft=draft,
                reviewer_membership=membership,
                action=ReviewAction.REJECTED,
                note="Reverted the automatic update.",
            )
        )
        for update in self.updates:
            old = await session.scalar(
                select(KnowledgeDraft)
                .where(
                    KnowledgeDraft.organization_id == draft.organization_id,
                    KnowledgeDraft.id == update.replaced_draft_id,
                )
                .with_for_update()
                .options(selectinload(KnowledgeDraft.topic))
            )
            if old.status is not DraftStatus.APPROVED:
                entry = await approve_draft(session, old, membership)
                entry.approved_review.note = (
                    "Restored by reverting an automatic update."
                )
                old.updated_at = now
        self._close(UpdateStatus.REVERTED, now)

    def _close(self, status: UpdateStatus, now: datetime) -> None:
        for update in self.updates:
            update.status = status
            update.reviewer_membership_id = self.membership.id
            update.reviewed_at = now
