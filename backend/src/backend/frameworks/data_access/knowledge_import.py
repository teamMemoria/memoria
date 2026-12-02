"""Store knowledge-pipeline output as pending drafts for an authorized reviewer.

The pipeline (``knowledge-pipeline/1``) returns drafts with cited passages,
groups with duplicate links and matches to approved entries, possible
conflicts, and its own verification hints. This module checks that output and
stores it as pending for review:

* only the built-in Layer 2 pilot can auto-approve, and only facts most calls
  agree on (see ``agrees``); a known publisher source is attached when there is one;
* a draft a reviewer has edited, unapproved or otherwise decided keeps its content;
* possible conflicts go to ``knowledge_conflicts`` and never change an entry's
  status, so they stay separate from disputes a reviewer confirms.

Importing the same output again changes nothing. Each draft is keyed by the
pipeline's draft ID and each conflict by its conflict ID, and counts are
computed from stored rows, so reprocessing cannot add duplicates or inflate
distinct-conversation counts.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time
from functools import partial
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.entities.inferred_knowledge import AgreementSettings
from backend.entities.knowledge import automatically_approves
from backend.entities.knowledge_import import (
    CONFLICT_STATUSES,
    CONSENSUS_PREFIX,
    IMPORTABLE_STATUSES,
    PASSAGE_SPEAKERS,
    PIPELINE_SCHEMA,
    TURN_ID,
    CitedPassage,
    DraftSkippedError,
    ImportRejectedError,
    ImportResult,
    KnowledgePipelineAdapter,
    KnowledgePipelineUnavailableError,
    UnconfiguredKnowledgePipeline,
    check_output,
    cited_passages,
    is_text,
    similarity_score,
)
from backend.entities.knowledge_updates import may_replace
from backend.entities.policies import pinned_draft_reference
from backend.entities.results import ResolutionStatus
from backend.frameworks.data_access.clock import utc_now
from backend.frameworks.data_access.database import (
    SessionFactory,
    load_membership,
    unavailable_on_database_error,
)
from backend.frameworks.data_access.knowledge_approval import (
    approve_draft,
    open_conflict,
)
from backend.frameworks.data_access.knowledge_updates import replace_answers
from backend.frameworks.data_access.locks import IMPORT_LOCK
from backend.frameworks.database.models import (
    Conversation,
    DraftStatus,
    EntryStatus,
    KnowledgeConflict,
    KnowledgeDraft,
    KnowledgeDraftEntryMatch,
    KnowledgeDraftPassage,
    KnowledgeEntry,
    KnowledgeReview,
    Organization,
    ReviewAction,
    Topic,
)
from backend.interface_adapters.ports import RecordNotFoundError
from backend.use_cases.knowledge import KnowledgeImportInteractor

MANAGER_CHANGED_DRAFT = KnowledgeDraft.reviews.any(
    KnowledgeReview.action.in_((ReviewAction.EDITED, ReviewAction.UNAPPROVED))
)
# Rejected, but only ever by the System, never by a Manager. Such a draft can
# come back if the calls suggest it again.
SYSTEM_REJECTED_DRAFT = (KnowledgeDraft.status == DraftStatus.REJECTED) & ~(
    KnowledgeDraft.reviews.any(
        (KnowledgeReview.action == ReviewAction.REJECTED)
        & KnowledgeReview.reviewer_membership_id.is_not(None)
    )
)


def _started_at(day: date | None, at: datetime | None) -> datetime | None:
    """When the call happened: the source's real date if it has one."""
    if day is not None:
        return datetime.combine(day, time.min, UTC)
    return at


async def _approved_alternatives(session, draft) -> list[KnowledgeDraft]:
    """Other approved answers in the draft's topic."""
    return list(
        await session.scalars(
            select(KnowledgeDraft).where(
                KnowledgeDraft.organization_id == draft.organization_id,
                KnowledgeDraft.topic_id == draft.topic_id,
                KnowledgeDraft.id != draft.id,
                KnowledgeDraft.status == DraftStatus.APPROVED,
            )
        )
    )


@dataclass
class KnowledgeImportService:
    sessions: SessionFactory
    adapter: KnowledgePipelineAdapter = field(
        default_factory=UnconfiguredKnowledgePipeline
    )
    now: Callable[[], datetime] = utc_now
    generate: Callable[[str, list[dict]], dict] | None = None
    source_prefix: str | None = None
    # Draft keys this pipeline owns. Pending drafts under them that it stops
    # suggesting are closed. Empty means drafts are never closed.
    draft_prefixes: tuple[str, ...] = ()
    # Set to turn on automatic approval of facts the calls agree on.
    auto_approval: AgreementSettings | None = None

    async def run(
        self, organization_id: str, *, requested_by: str | None = None
    ) -> ImportResult:
        """Run the configured pipeline and store its output."""

        async def run_pipeline(scope):
            if self.generate is None:
                return await asyncio.to_thread(self.adapter.run, scope)
            from backend.frameworks.data_access.assessment_storage import (
                validate_prepared,
            )

            async with self.sessions() as session:
                rows = await session.execute(
                    select(
                        Conversation.canonical_evidence,
                        Conversation.conversation_date,
                        Conversation.synthetic_started_at,
                    )
                    .join(Organization, Organization.id == Conversation.organization_id)
                    .where(
                        Organization.slug == scope,
                        Conversation.source_dataset == "ABCD",
                        Conversation.canonical_evidence["conversations"][0][
                            "split"
                        ].as_string()
                        == "train",
                        Conversation.canonical_evidence["conversations"][0][
                            "id"
                        ].as_string()
                        == Conversation.original_id,
                    )
                    .order_by(Conversation.original_id)
                )
                conversations = [
                    {**validate_prepared(source), "started_at": _started_at(day, at)}
                    for source, day, at in rows
                ]
            return await asyncio.to_thread(self.generate, scope, conversations)

        store = partial(
            self.import_output, approver_id=requested_by if self.generate else None
        )
        return await KnowledgeImportInteractor(store, run_pipeline).execute(
            organization_id
        )

    @unavailable_on_database_error
    async def import_output(
        self, organization_id: str, output: Any, *, approver_id: str | None = None
    ) -> ImportResult:
        check_output(organization_id, output)
        async with self.sessions() as session:
            organization = await session.scalar(
                select(Organization).where(Organization.slug == organization_id)
            )
            if organization is None:
                raise RecordNotFoundError("Organization not found")
            # One import per organization at a time, so two runs cannot both
            # insert the same draft or undo each other's group facts.
            await session.execute(
                select(func.pg_advisory_xact_lock(IMPORT_LOCK, organization.id))
            )
            result = ImportResult()
            try:
                stored = await self._store_drafts(session, organization, output, result)
                await self._store_groups(session, organization, output, stored, result)
                await self._store_conflicts(
                    session, organization, output, stored, result
                )
            except (TypeError, AttributeError) as error:
                # A value of the wrong type somewhere in the output: store nothing.
                await session.rollback()
                raise ImportRejectedError(
                    "The pipeline output has a value of the wrong type."
                ) from error
            membership = approver_id and await load_membership(
                session, organization_id, approver_id
            )
            if membership and membership.can_approve_knowledge:
                if self.draft_prefixes:
                    await self._close_unsuggested(
                        session, organization, membership, output["drafts"]
                    )
                if self.auto_approval is not None:
                    await self._auto_approve(
                        session, membership, stored, output["drafts"]
                    )
            await session.commit()
            return result

    async def _close_unsuggested(self, session, organization, membership, drafts):
        """Close pending drafts this pipeline no longer suggests.

        Otherwise an answer the calls moved away from would wait in the queue
        forever. Drafts a Manager edited are left alone. The System rejects the
        rest, so they come back if the calls suggest them again.
        """
        suggested = [draft["draft_id"] for draft in drafts]
        now = self.now()
        for draft in await session.scalars(
            select(KnowledgeDraft)
            .where(
                KnowledgeDraft.organization_id == organization.id,
                KnowledgeDraft.status == DraftStatus.PENDING,
                or_(
                    *(
                        KnowledgeDraft.source_key.startswith(prefix)
                        for prefix in self.draft_prefixes
                    )
                ),
                KnowledgeDraft.source_key.not_in(suggested),
                ~MANAGER_CHANGED_DRAFT,
            )
            .with_for_update()
        ):
            draft.status = DraftStatus.REJECTED
            draft.updated_at = now
            session.add(
                KnowledgeReview(
                    organization_id=organization.id,
                    draft=draft,
                    initiated_by_membership_id=membership.id,
                    action=ReviewAction.REJECTED,
                    note="Closed automatically: the calls no longer suggest this answer.",
                )
            )

    async def _auto_approve(self, session, membership, stored, drafts):
        for item in drafts:
            draft = stored.get(item["draft_id"])
            if "agreement" not in item or draft is None:
                continue
            support, total = item["agreement"]
            await session.refresh(draft, ["topic"])
            replaced = await _approved_alternatives(session, draft)
            if not may_replace(bool(replaced), "changed_at" in item):
                continue
            conflict, manager_changed = (
                await session.execute(
                    select(open_conflict(draft), MANAGER_CHANGED_DRAFT).where(
                        KnowledgeDraft.id == draft.id
                    )
                )
            ).one()
            if not automatically_approves(
                (support, total),
                self.auto_approval,
                pending=draft.status is DraftStatus.PENDING,
                duplicate=draft.duplicate_of_id is not None,
                has_conflict=conflict,
                manager_changed=manager_changed,
                disputed=draft.topic.disputed,
            ):
                continue
            source = pinned_draft_reference(
                draft.source_key,
                draft.answer_text,
                draft.edited_question,
                draft.verification_reference,
            )
            if source is not None:
                draft.verification_reference = source
            entry = await approve_draft(session, draft, membership, automatic=True)
            entry.approved_review.verified_reference_url = source and source["url"]
            entry.approved_review.note = (
                f"Automatically approved: {support}/{total} calls agreed."
            )
            if replaced:
                await replace_answers(
                    session,
                    membership,
                    draft,
                    replaced,
                    datetime.fromisoformat(item["changed_at"]),
                    (support, total),
                )

    async def _store_drafts(
        self,
        session: AsyncSession,
        organization: Organization,
        output: dict[str, Any],
        result: ImportResult,
    ) -> dict[str, KnowledgeDraft]:
        verification = {
            item["draft_id"]: item.get("verification_status")
            for item in (output.get("verification") or {}).get("results") or []
            if isinstance(item, dict) and isinstance(item.get("draft_id"), str)
        }
        stored: dict[str, KnowledgeDraft] = {}
        for draft in output["drafts"]:
            draft_id = draft["draft_id"]
            if draft_id in stored:
                result.skipped.append({"draftId": draft_id, "reason": "repeated"})
                continue
            try:
                passages = cited_passages(draft)
                question = draft.get("question")
                if (
                    not is_text(draft.get("answer"))
                    or not is_text(draft.get("topic"))
                    or (question is not None and not isinstance(question, str))
                ):
                    raise DraftSkippedError("invalid-draft")
            except DraftSkippedError as error:
                result.skipped.append({"draftId": draft_id, "reason": str(error)})
                continue

            conversations = await self._conversations(
                session, organization, {p.conversation_key for p in passages}
            )
            reason = self._check_passages(passages, conversations)
            if reason is not None:
                result.skipped.append({"draftId": draft_id, "reason": reason})
                continue

            existing_row = (
                await session.execute(
                    select(
                        KnowledgeDraft,
                        MANAGER_CHANGED_DRAFT,
                        SYSTEM_REJECTED_DRAFT,
                    )
                    .where(
                        KnowledgeDraft.organization_id == organization.id,
                        KnowledgeDraft.source_key == draft_id,
                    )
                    .options(
                        selectinload(KnowledgeDraft.passages),
                        selectinload(KnowledgeDraft.supporting_conversations),
                    )
                    # Held until commit, so a reviewer's decision cannot land between
                    # the "still pending" check below and the update.
                    .with_for_update()
                )
            ).one_or_none()
            existing, manager_changed, replaced = (
                existing_row if existing_row is not None else (None, False, False)
            )
            if existing is not None and (
                manager_changed
                or (existing.status is not DraftStatus.PENDING and not replaced)
                or (
                    self.source_prefix == CONSENSUS_PREFIX
                    and not draft_id.startswith(CONSENSUS_PREFIX)
                    and existing.answer_text != draft["answer"]
                )
            ):
                # The reviewer's content takes priority over another import.
                stored[draft_id] = existing
                result.unchanged += 1
                continue

            # The dataset of the first answer passage, so the same output
            # always picks the same topic.
            first_answer = next(p for p in passages if p.role == "answer")
            topic = await self._topic(
                session,
                organization,
                conversations[first_answer.conversation_key].source_dataset,
                draft["topic"],
            )
            hint = verification.get(draft_id)
            content = {
                "topic_id": topic.id,
                "question": draft.get("question") or None,
                "answer_text": draft["answer"],
                "ml_verification": hint[:30] if isinstance(hint, str) else None,
            }
            passage_rows = [
                (
                    p.role,
                    position,
                    conversations[p.conversation_key].id,
                    p.turn_number,
                    p.speaker,
                    p.quote,
                    p.span,
                    p.source_key,
                    p.source_version,
                )
                for position, p in enumerate(passages)
            ]
            sources = sorted(
                {conversation.id for conversation in conversations.values()}
            )

            new_passages = [
                KnowledgeDraftPassage(
                    organization_id=organization.id,
                    role=role,
                    position=position,
                    conversation_id=conversation_id,
                    turn_number=turn_number,
                    speaker=speaker,
                    quote=quote,
                    span_start=span[0],
                    span_end=span[1],
                    source_key=source_key,
                    source_version=source_version,
                )
                for (
                    role,
                    position,
                    conversation_id,
                    turn_number,
                    speaker,
                    quote,
                    span,
                    source_key,
                    source_version,
                ) in passage_rows
            ]
            if existing is None:
                row = KnowledgeDraft(
                    organization_id=organization.id,
                    source_key=draft_id,
                    status=DraftStatus.PENDING,
                    updated_at=self.now(),
                    passages=new_passages,
                    supporting_conversations=list(conversations.values()),
                    **content,
                )
                session.add(row)
                result.created += 1
            else:
                row = existing
                if replaced:
                    # The calls are back to an answer the System replaced, so
                    # it's a draft again and can be approved like any other.
                    row.status = DraftStatus.PENDING
                same = (
                    not replaced
                    and all(
                        getattr(row, key) == value for key, value in content.items()
                    )
                    and self._passage_rows(row) == passage_rows
                    and sorted(c.id for c in row.supporting_conversations) == sources
                )
                if same:
                    stored[draft_id] = row
                    result.unchanged += 1
                    continue
                for key, value in content.items():
                    setattr(row, key, value)
                row.updated_at = self.now()
                # Passages and sources describe the current output; replace them.
                # The old passages go first so their positions can be reused.
                row.passages.clear()
                await session.flush()
                row.passages = new_passages
                row.supporting_conversations = list(conversations.values())
                result.updated += 1
            await session.flush()
            stored[draft_id] = row
        return stored

    @staticmethod
    def _passage_rows(row: KnowledgeDraft) -> list[tuple]:
        return [
            (
                p.role,
                p.position,
                p.conversation_id,
                p.turn_number,
                p.speaker,
                p.quote,
                (p.span_start, p.span_end),
                p.source_key,
                p.source_version,
            )
            for p in sorted(row.passages, key=lambda p: p.position)
        ]

    async def _conversations(
        self,
        session: AsyncSession,
        organization: Organization,
        keys: set[tuple[str, str]],
    ) -> dict[tuple[str, str], Conversation]:
        found = {}
        for dataset, original_id in keys:
            conversation = await session.scalar(
                select(Conversation)
                .where(
                    Conversation.organization_id == organization.id,
                    Conversation.source_dataset == dataset,
                    Conversation.original_id == original_id,
                )
                .options(selectinload(Conversation.turns))
            )
            if conversation is not None:
                found[(dataset, original_id)] = conversation
        return found

    @staticmethod
    def _check_passages(
        passages: list[CitedPassage], conversations: dict[tuple[str, str], Conversation]
    ) -> str | None:
        """Every passage must quote a stored turn of a stored conversation."""
        for passage in passages:
            conversation = conversations.get(passage.conversation_key)
            if conversation is None:
                return "conversation-not-found"
            canonical = conversation.canonical_evidence
            if (
                canonical
                and passage.source_version
                != canonical["conversations"][0]["transcript_version"]
            ):
                return "source-version-mismatch"
            turn = next(
                (t for t in conversation.turns if t.line_number == passage.turn_number),
                None,
            )
            if (
                turn is None
                or turn.speaker.value != passage.speaker
                or turn.text[passage.span[0] : passage.span[1]] != passage.quote
            ):
                return "passage-not-in-transcript"
        return None

    async def _topic(
        self,
        session: AsyncSession,
        organization: Organization,
        source_dataset: str,
        name: str,
    ) -> Topic:
        name = name.strip()[:100]
        topic = await session.scalar(
            select(Topic).where(
                Topic.organization_id == organization.id,
                Topic.source_dataset == source_dataset,
                Topic.name == name,
            )
        )
        if topic is None:
            topic = Topic(
                organization_id=organization.id,
                source_dataset=source_dataset,
                name=name,
            )
            session.add(topic)
            await session.flush()
        return topic

    async def _store_groups(
        self,
        session: AsyncSession,
        organization: Organization,
        output: dict[str, Any],
        stored: dict[str, KnowledgeDraft],
        result: ImportResult,
    ) -> None:
        """Group membership, duplicate links and matches to approved entries.

        Each import is the pipeline's complete current view, so these replace
        what earlier imports stored for every pending pipeline draft, including
        drafts this output no longer mentions. Decided drafts keep theirs.
        """
        groups = (output.get("groups") or {}).get("groups") or []
        entry_ids = set(
            await session.scalars(
                select(KnowledgeEntry.id).where(
                    KnowledgeEntry.organization_id == organization.id,
                    KnowledgeEntry.status != EntryStatus.WITHDRAWN,
                )
            )
        )
        pending = {
            key: row for key, row in stored.items() if row.status is DraftStatus.PENDING
        }
        pending_pipeline_drafts = (
            KnowledgeDraft.organization_id == organization.id,
            KnowledgeDraft.source_key.is_not(None),
            KnowledgeDraft.status == DraftStatus.PENDING,
            *(
                [KnowledgeDraft.source_key.startswith(self.source_prefix)]
                if self.source_prefix
                else []
            ),
        )
        await session.execute(
            update(KnowledgeDraft)
            .where(*pending_pipeline_drafts)
            .values(group_key=None, duplicate_of_id=None, duplicate_similarity=None)
            .execution_options(synchronize_session="fetch")
        )
        await session.execute(
            delete(KnowledgeDraftEntryMatch).where(
                KnowledgeDraftEntryMatch.organization_id == organization.id,
                KnowledgeDraftEntryMatch.draft_id.in_(
                    select(KnowledgeDraft.id).where(*pending_pipeline_drafts)
                ),
            )
        )
        matched: set[tuple[int, int]] = set()

        for group in groups:
            if not isinstance(group, dict) or not is_text(group.get("group_id")):
                continue
            members = [
                pending[draft_id]
                for draft_id in group.get("member_draft_ids") or []
                if draft_id in pending
            ]
            for row in members:
                row.group_key = group["group_id"][:100]
            for duplicate in group.get("duplicates") or []:
                if not isinstance(duplicate, dict):
                    continue
                row = pending.get(duplicate.get("draft_id"))
                original = stored.get(duplicate.get("duplicate_of"))
                if row is not None and original is not None and original is not row:
                    row.duplicate_of_id = original.id
                    row.duplicate_similarity = similarity_score(
                        duplicate.get("similarity")
                    )
            for match in group.get("existing_matches") or []:
                if not isinstance(match, dict):
                    continue
                entry_id = str(match.get("entry_id", ""))
                similarity = similarity_score(match.get("similarity"))
                if (
                    not entry_id.isdigit()
                    or int(entry_id) not in entry_ids
                    or similarity is None
                ):
                    result.skipped.append(
                        {"entryId": entry_id, "reason": "entry-not-found"}
                    )
                    continue
                for row in members:
                    # The same entry may be listed twice; store each pair once.
                    if (row.id, int(entry_id)) in matched:
                        continue
                    matched.add((row.id, int(entry_id)))
                    session.add(
                        KnowledgeDraftEntryMatch(
                            organization_id=organization.id,
                            draft_id=row.id,
                            entry_id=int(entry_id),
                            kind=str(match.get("kind", "similar"))[:30],
                            similarity=similarity,
                        )
                    )
        await session.flush()

    async def _store_conflicts(
        self,
        session: AsyncSession,
        organization: Organization,
        output: dict[str, Any],
        stored: dict[str, KnowledgeDraft],
        result: ImportResult,
    ) -> None:
        conflicts = (output.get("conflicts") or {}).get("possible_conflicts") or []
        entry_ids = set(
            await session.scalars(
                select(KnowledgeEntry.id).where(
                    KnowledgeEntry.organization_id == organization.id,
                    KnowledgeEntry.status != EntryStatus.WITHDRAWN,
                )
            )
        )

        def side(value: Any) -> tuple[str, int] | None:
            if not isinstance(value, dict):
                return None
            draft_id = value.get("draft_id")
            if (
                value.get("type") == "draft"
                and isinstance(draft_id, str)
                and draft_id in stored
            ):
                return "draft", stored[value["draft_id"]].id
            entry_id = str(value.get("entry_id", ""))
            if (
                value.get("type") == "existing_entry"
                and entry_id.isdigit()
                and int(entry_id) in entry_ids
            ):
                return "entry", int(entry_id)
            return None

        rejected = {
            draft.id
            for draft in stored.values()
            if draft.status is DraftStatus.REJECTED
        }
        current: set[str] = set()
        for conflict in conflicts:
            if not isinstance(conflict, dict) or not is_text(
                conflict.get("conflict_id")
            ):
                continue
            key = conflict["conflict_id"][:100]
            sides = [side(conflict.get("a")), side(conflict.get("b"))]
            drafts = [value for kind, value in filter(None, sides) if kind == "draft"]
            entries = [value for kind, value in filter(None, sides) if kind == "entry"]
            if (
                None in sides
                or not drafts
                or not isinstance(conflict.get("status"), str)
                or conflict["status"] not in CONFLICT_STATUSES
                or not is_text(conflict.get("explanation"))
            ):
                result.skipped.append({"conflictId": key, "reason": "unresolved-side"})
                continue
            if rejected.intersection(drafts):
                # A Manager already turned this answer down, so it can't
                # block anything. Leaving it out also drops old open ones.
                continue
            values = {
                "kind": str(conflict.get("kind", "conflict"))[:30],
                "status": conflict["status"],
                "explanation": conflict["explanation"],
                "draft_id": drafts[0],
                "other_draft_id": drafts[1] if len(drafts) > 1 else None,
                "other_entry_id": entries[0] if entries else None,
            }
            existing = await session.scalar(
                select(KnowledgeConflict).where(
                    KnowledgeConflict.organization_id == organization.id,
                    KnowledgeConflict.source_key == key,
                )
            )
            if existing is None:
                session.add(
                    KnowledgeConflict(
                        organization_id=organization.id,
                        source_key=key,
                        updated_at=self.now(),
                        **values,
                    )
                )
            elif any(getattr(existing, k) != v for k, v in values.items()):
                for k, v in values.items():
                    setattr(existing, k, v)
                existing.updated_at = self.now()
            current.add(key)
            result.conflicts_stored += 1
        await session.flush()
        # Conflicts the pipeline no longer reports are no longer suspected.
        await session.execute(
            delete(KnowledgeConflict).where(
                KnowledgeConflict.organization_id == organization.id,
                KnowledgeConflict.source_key.not_in(current),
                *(
                    [KnowledgeConflict.source_key.startswith(self.source_prefix)]
                    if self.source_prefix
                    else []
                ),
                KnowledgeConflict.lifecycle_status == ResolutionStatus.OPEN,
                KnowledgeConflict.draft_id.not_in(
                    select(KnowledgeDraft.id)
                    .join(KnowledgeDraft.topic)
                    .where(Topic.disputed.is_(True))
                ),
            )
        )


__all__ = [
    "CONFLICT_STATUSES",
    "IMPORTABLE_STATUSES",
    "IMPORT_LOCK",
    "PASSAGE_SPEAKERS",
    "PIPELINE_SCHEMA",
    "TURN_ID",
    "CitedPassage",
    "DraftSkippedError",
    "ImportRejectedError",
    "ImportResult",
    "KnowledgePipelineAdapter",
    "KnowledgePipelineUnavailableError",
    "UnconfiguredKnowledgePipeline",
    "check_output",
    "cited_passages",
    "is_text",
    "similarity_score",
]
