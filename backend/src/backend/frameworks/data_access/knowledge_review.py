"""The knowledge review queue: drafts waiting on an authorized reviewer.

Every query is scoped to the reviewer's organization, and drafts
are never shown to agents: the approved-knowledge routes read
``knowledge_entries`` only.
"""

import json
from collections import defaultdict

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.entities.identity import Permission
from backend.entities.knowledge import (
    DraftContent,
    DraftDecisionState,
    KnowledgeDecisionRejected,
    KnowledgeInput,
    require_pending,
    verified_attachment,
)
from backend.entities.policies import pinned_draft_reference
from backend.entities.results import ResolutionStatus
from backend.frameworks.data_access.authored_policies import AuthoredPolicies
from backend.frameworks.data_access.clock import utc_now
from backend.frameworks.data_access.database import (
    SPEAKER_NAMES,
    SessionFactory,
    current_user_for,
    load_membership,
    parse_id,
    unavailable_on_database_error,
)
from backend.frameworks.data_access.knowledge_approval import (
    approve_draft,
    open_conflict,
)
from backend.frameworks.data_access.knowledge_health import settle_topic_dispute
from backend.frameworks.data_access.knowledge_import import IMPORT_LOCK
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
    knowledge_draft_conversations,
)
from backend.interface_adapters.ports import RecordNotFoundError
from backend.interface_adapters.presenters.knowledge_review import (
    draft_schema,
    draft_version,
    knowledge_decision,
)
from backend.schemas.knowledge_review import (
    EditKnowledgeDraftInput,
    KnowledgeQueueCounts,
    KnowledgeReviewDetail,
)
from backend.schemas.knowledge_review import KnowledgeDraft as KnowledgeDraftSchema
from backend.use_cases.knowledge import KnowledgeInteractor

STATUS_NAMES = {
    DraftStatus.PENDING: "draft",
    DraftStatus.APPROVED: "approved",
    DraftStatus.REJECTED: "rejected",
}
SPEAKERS_BY_VALUE = {speaker.value: name for speaker, name in SPEAKER_NAMES.items()}


async def _approver(
    session: AsyncSession, organization_id: str, user_id: str
) -> OrganizationMembership:
    membership = await load_membership(session, organization_id, user_id)
    if membership is None or not current_user_for(membership).has(
        Permission.KNOWLEDGE_APPROVE
    ):
        # Routes check the permission first; this keeps the provider safe on its own.
        raise RecordNotFoundError("Knowledge draft not found")
    return membership


async def _group_counts(
    session: AsyncSession, organization_id: int, drafts: list[KnowledgeDraft]
) -> dict[int, int]:
    """Distinct stored conversations behind each draft's group (or the draft alone)."""
    groups = {draft.group_key for draft in drafts if draft.group_key}
    by_group: dict[str, int] = {}
    if groups:
        rows = await session.execute(
            select(
                KnowledgeDraft.group_key,
                func.count(
                    func.distinct(knowledge_draft_conversations.c.conversation_id)
                ),
            )
            .join(
                knowledge_draft_conversations,
                (knowledge_draft_conversations.c.draft_id == KnowledgeDraft.id)
                & (
                    knowledge_draft_conversations.c.organization_id
                    == KnowledgeDraft.organization_id
                ),
            )
            .where(
                KnowledgeDraft.organization_id == organization_id,
                KnowledgeDraft.group_key.in_(groups),
            )
            .group_by(KnowledgeDraft.group_key)
        )
        by_group = dict(rows.all())
    return {
        draft.id: by_group.get(draft.group_key, 0)
        if draft.group_key
        else len({c.id for c in draft.supporting_conversations})
        for draft in drafts
    }


class DatabaseKnowledgeReviewProvider:
    def __init__(self, sessions: SessionFactory, authored_policies: AuthoredPolicies):
        self._sessions = sessions
        self._authored_policies = authored_policies

    async def _load(
        self, session: AsyncSession, organization_id: int, draft_ids: list[int] | None
    ) -> list[KnowledgeDraftSchema]:
        query = (
            select(KnowledgeDraft)
            .where(KnowledgeDraft.organization_id == organization_id)
            .options(
                selectinload(KnowledgeDraft.topic),
                selectinload(KnowledgeDraft.passages),
                selectinload(KnowledgeDraft.supporting_conversations),
                selectinload(KnowledgeDraft.reviews)
                .selectinload(KnowledgeReview.reviewer_membership)
                .selectinload(OrganizationMembership.user),
            )
            .order_by(KnowledgeDraft.id)
        )
        if draft_ids is not None:
            query = query.where(KnowledgeDraft.id.in_(draft_ids))
        drafts = list(await session.scalars(query))
        ids = [draft.id for draft in drafts]
        conflicts: dict[int, list[KnowledgeConflict]] = defaultdict(list)
        matches: dict[int, list[KnowledgeDraftEntryMatch]] = defaultdict(list)
        if ids:
            for conflict in await session.scalars(
                select(KnowledgeConflict)
                .where(
                    KnowledgeConflict.organization_id == organization_id,
                    KnowledgeConflict.lifecycle_status == ResolutionStatus.OPEN,
                    KnowledgeConflict.draft_id.in_(ids)
                    | KnowledgeConflict.other_draft_id.in_(ids),
                )
                .order_by(KnowledgeConflict.id)
            ):
                for draft_id in {conflict.draft_id, conflict.other_draft_id}:
                    if draft_id in ids:
                        conflicts[draft_id].append(conflict)
            for match in await session.scalars(
                select(KnowledgeDraftEntryMatch)
                .where(
                    KnowledgeDraftEntryMatch.organization_id == organization_id,
                    KnowledgeDraftEntryMatch.draft_id.in_(ids),
                )
                .order_by(
                    KnowledgeDraftEntryMatch.similarity.desc(),
                    KnowledgeDraftEntryMatch.entry_id,
                )
            ):
                matches[match.draft_id].append(match)
        counts = await _group_counts(session, organization_id, drafts)
        return [
            draft_schema(
                draft,
                counts[draft.id],
                conflicts[draft.id],
                matches[draft.id],
                authored_policy_version=self._authored_policies.version_for(draft),
            )
            for draft in drafts
        ]

    @unavailable_on_database_error
    async def list_for_approver(
        self,
        organization_id,
        user_id,
        status="all",
        query="",
        possible_conflicts_only=False,
    ):
        async with self._sessions() as session:
            membership = await _approver(session, organization_id, user_id)
            drafts = await self._load(session, membership.organization_id, None)
        search = query.strip().casefold()
        selected = [
            draft
            for draft in drafts
            if (status == "all" or draft.status == status)
            and (not possible_conflicts_only or draft.possible_conflicts)
            and (
                not search
                or search
                in " ".join(
                    [
                        draft.id,
                        draft.topic,
                        draft.title,
                        draft.question or "",
                        *draft.paragraphs,
                    ]
                ).casefold()
            )
        ]
        # Newest first, as the frontend's queue shows them.
        return sorted(
            selected, key=lambda draft: (draft.updated_at, draft.id), reverse=True
        )

    @unavailable_on_database_error
    async def counts(self, organization_id, user_id):
        drafts = await self.list_for_approver(organization_id, user_id)
        return KnowledgeQueueCounts(
            total=len(drafts),
            draft=sum(draft.status == "draft" for draft in drafts),
            approved=sum(draft.status == "approved" for draft in drafts),
            rejected=sum(draft.status == "rejected" for draft in drafts),
            with_possible_conflicts=sum(
                bool(draft.possible_conflicts) for draft in drafts
            ),
        )

    @unavailable_on_database_error
    async def get_for_approver(self, organization_id, user_id, draft_id):
        key = parse_id(draft_id)
        async with self._sessions() as session:
            membership = await _approver(session, organization_id, user_id)
            if key is None:
                return None
            drafts = await self._load(session, membership.organization_id, [key])
        if not drafts:
            return None
        # Only knowledge approvers reach this, so they hold the permission to decide.
        return KnowledgeReviewDetail(
            entry=drafts[0], can_decide=True, can_edit=drafts[0].status == "draft"
        )

    @unavailable_on_database_error
    async def edit_draft(
        self, organization_id, user_id, draft_id, edit: EditKnowledgeDraftInput
    ):
        async with self._sessions() as session:
            tx = await self._locked_draft(session, organization_id, user_id, draft_id)
            await KnowledgeInteractor().edit(
                edit.version, DraftContent(edit.title, edit.question, edit.guidance), tx
            )
            return await self._commit_detail(tx)

    @unavailable_on_database_error
    async def attach_verification(self, organization_id, user_id, draft_id, reference):
        async with self._sessions() as session:
            tx = await self._locked_draft(session, organization_id, user_id, draft_id)
            pending, version = tx.version_state()
            require_pending(pending, version, reference.version)
            draft = tx.draft
            draft.verification_reference = verified_attachment(
                draft.source_key,
                draft.answer_text,
                draft.edited_question,
                reference.title,
                reference.url,
                reference.quote,
            )
            return await self._commit_detail(tx)

    @unavailable_on_database_error
    async def decide(self, organization_id, user_id, draft_id, outcome, decision):
        async with self._sessions() as session:
            tx = await self._locked_draft(session, organization_id, user_id, draft_id)
            await KnowledgeInteractor().execute(
                KnowledgeInput(
                    outcome,
                    decision.version,
                    decision.verified_reference_url,
                    decision.reason,
                    decision.authored_policy_version,
                ),
                tx,
            )
            return await self._commit_detail(tx)

    async def _commit_detail(self, tx):
        await tx.session.flush()
        [updated] = await self._load(
            tx.session, tx.draft.organization_id, [tx.draft.id]
        )
        await tx.session.commit()
        return updated

    async def _locked_draft(self, session, organization_id, user_id, draft_id):
        membership = await _approver(session, organization_id, user_id)
        await session.execute(
            select(func.pg_advisory_xact_lock(IMPORT_LOCK, membership.organization_id))
        )
        draft = await session.scalar(
            select(KnowledgeDraft)
            .where(
                KnowledgeDraft.organization_id == membership.organization_id,
                KnowledgeDraft.id == parse_id(draft_id),
            )
            .with_for_update()
            .options(selectinload(KnowledgeDraft.topic))
        )
        if draft is None:
            raise RecordNotFoundError("Knowledge draft not found")
        return KnowledgeTransaction(session, draft, membership, self._authored_policies)


class KnowledgeTransaction:
    """Draft and conflict snapshot protected by the original advisory/row locks."""

    def __init__(self, session, draft, membership, authored_policies: AuthoredPolicies):
        self.session, self.draft, self.membership = session, draft, membership
        self._authored_policies = authored_policies
        self.reference = pinned_draft_reference(
            draft.source_key,
            draft.answer_text,
            draft.edited_question,
            draft.verification_reference,
            allow_legacy=True,
        )

    def version_state(self) -> tuple[bool, str]:
        return self.draft.status is DraftStatus.PENDING, draft_version(self.draft)

    def content(self) -> tuple[DraftContent, str, str | None]:
        draft = self.draft
        return (
            DraftContent(draft.title, draft.edited_question, draft.answer_text),
            draft.question or draft.topic.name,
            draft.question,
        )

    async def save_edit(
        self, content: DraftContent, changes_guidance: bool, version: str
    ) -> None:
        draft = self.draft
        self.session.add(
            KnowledgeReview(
                organization_id=draft.organization_id,
                draft_id=draft.id,
                reviewer_membership_id=self.membership.id,
                action=ReviewAction.EDITED,
                note=json.dumps(
                    {
                        "version": version,
                        "title": draft.title or draft.question or draft.topic.name,
                        "question": draft.edited_question or draft.question,
                        "guidance": draft.answer_text,
                        "verificationReference": draft.verification_reference,
                    }
                ),
            )
        )
        if changes_guidance:
            draft.embedding = None
            draft.ml_verification = None
        draft.title = content.title
        draft.edited_question = content.question
        draft.answer_text = content.guidance
        draft.verification_reference = None
        draft.updated_at = utc_now()

    async def state(self):
        draft = self.draft
        conflicts = await self.session.scalar(select(open_conflict(draft)))
        return DraftDecisionState(
            *self.version_state(),
            self.reference,
            bool(conflicts),
            bool(draft.duplicate_of_id),
            self._authored_policies.version_for(draft),
            approved=draft.status == DraftStatus.APPROVED,
        )

    async def save(self, decision):
        session, draft, membership = self.session, self.draft, self.membership
        if decision.outcome == "approved":
            if decision.authored_policy_version is None:
                # The interactor has checked the draft version and exact source URL.
                draft.verification_reference = self.reference
            entry = await approve_draft(session, draft, membership)
            if decision.authored_policy_version is not None:
                entry.approved_review.note = (
                    "Approved as Memoria policy for future calls. "
                    f"Published version {decision.authored_policy_version}."
                )
            else:
                entry.approved_review.verified_reference_url = (
                    draft.verification_reference["url"]
                )
        else:
            draft.status = DraftStatus.REJECTED
            # A rejected answer can't contradict anything, so its conflicts
            # stop blocking the other side.
            await self._resolve_conflicts(
                (KnowledgeConflict.draft_id == draft.id)
                | (KnowledgeConflict.other_draft_id == draft.id),
                utc_now(),
            )
            session.add(
                KnowledgeReview(
                    organization_id=draft.organization_id,
                    draft=draft,
                    reviewer_membership=membership,
                    action=ReviewAction.REJECTED,
                    note=decision.reason.strip(),
                )
            )

    async def withdraw(self):
        session, draft, membership = self.session, self.draft, self.membership
        now = utc_now()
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
            await self._resolve_conflicts(
                KnowledgeConflict.other_entry_id.in_(withdrawn), now
            )
            await session.execute(
                delete(KnowledgeDraftEntryMatch).where(
                    KnowledgeDraftEntryMatch.organization_id == draft.organization_id,
                    KnowledgeDraftEntryMatch.entry_id.in_(withdrawn),
                )
            )
        draft.status = DraftStatus.PENDING
        draft.updated_at = now
        session.add(
            KnowledgeReview(
                organization_id=draft.organization_id,
                draft=draft,
                reviewer_membership=membership,
                action=ReviewAction.UNAPPROVED,
            )
        )

    async def _resolve_conflicts(self, condition, now):
        """Close the open conflicts matching `condition` and settle their topics."""
        session, organization_id = self.session, self.draft.organization_id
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


__all__ = [
    "KnowledgeDecisionRejected",
    "draft_schema",
    "draft_version",
    "knowledge_decision",
]
