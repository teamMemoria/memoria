from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from backend.schemas.base import ApiModel
from backend.schemas.knowledge import KnowledgeEntry

# Matches KnowledgeDraft and KnowledgeReviewDetail in frontend/src/types/knowledge.ts,
# with the pipeline evidence added. The frontend ignores fields it does not use.
DraftQueueStatus = Literal["all", "draft", "approved", "rejected"]


class ConversationPassage(ApiModel):
    conversation_id: str
    turn_number: int
    speaker: Literal["Agent", "Customer", "System action"]
    text: str
    # Where the quote came from, so a reviewer can check it against the source.
    role: Literal["question", "answer", "condition"]
    source_key: str
    source_version: str


class KnowledgeDecision(ApiModel):
    outcome: Literal["approved", "rejected"]
    reason: str | None
    manager_name: str
    decided_at: str


class VerificationReference(ApiModel):
    title: str
    url: str


class AttachVerificationInput(VerificationReference):
    version: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=2000)
    quote: str = Field(min_length=1, max_length=500)


class EditKnowledgeDraftInput(ApiModel):
    version: str = Field(min_length=1, max_length=100)
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)
    ]
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)
    ]
    guidance: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)
    ]


class PossibleConflict(ApiModel):
    """A conflict the pipeline suspects. Never a confirmed dispute."""

    id: str
    kind: str
    status: Literal["possible_conflict", "unresolved"]
    explanation: str
    other_draft_id: str | None
    other_entry_id: str | None


class KnowledgeUpdateNotice(ApiModel):
    """An answer this one replaced automatically, until a Manager reviews it."""

    replaced_draft_id: str
    replaced_title: str
    replaced_answer: str
    # The first call that still counted once the answer changed.
    calls_changed_at: str
    support: int
    total: int


class EntryMatch(ApiModel):
    entry_id: str
    kind: str
    similarity: float


class KnowledgeDraft(KnowledgeEntry):
    source_conversation_ids: list[str]
    updated_at: str
    passages: list[ConversationPassage]
    verification_reference: VerificationReference | None
    approval_reference: VerificationReference | None = None
    can_attach_verification: bool = False
    authored_policy_version: str | None = None
    decision: KnowledgeDecision | None
    question: str | None
    layer: Literal["layer1", "layer2"] | None = None
    # Distinct stored conversations behind this draft's group, counted once each.
    distinct_conversation_count: int
    duplicate_of_id: str | None
    possible_conflicts: list[PossibleConflict]
    existing_matches: list[EntryMatch]
    # The pipeline's own reading of its references; a hint, not a verification.
    ml_verification: str | None
    update: KnowledgeUpdateNotice | None = None


class KnowledgeReviewDetail(ApiModel):
    entry: KnowledgeDraft
    # Knowledge permission, separate from call review.
    can_decide: bool
    can_edit: bool = False


class KnowledgeQueueCounts(ApiModel):
    total: int
    draft: int
    approved: int
    rejected: int
    with_possible_conflicts: int


class KnowledgeImportResult(ApiModel):
    created: int
    updated: int
    unchanged: int
    skipped: list[dict[str, str]]
    conflicts_stored: int
    generation: list[dict] = Field(default_factory=list)


class KnowledgeDecisionInput(ApiModel):
    version: str = Field(min_length=1, max_length=100)
    verified_reference_url: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=4000)
    authored_policy_version: str | None = Field(default=None, max_length=100)


class UpdateReviewInput(ApiModel):
    version: str = Field(min_length=1, max_length=100)
