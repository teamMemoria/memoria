"""Knowledge decision requirements, independent of SQL and HTTP."""

from dataclasses import dataclass
from urllib.parse import urlparse

from backend.entities.inferred_knowledge import AgreementSettings, agrees
from backend.entities.policies import pinned_draft_reference


class KnowledgeDecisionRejected(ValueError):
    pass


@dataclass(frozen=True)
class KnowledgeInput:
    outcome: str
    version: str
    verified_reference_url: str | None
    reason: str | None
    authored_policy_version: str | None = None


@dataclass(frozen=True)
class DraftDecisionState:
    pending: bool
    version: str
    reference: dict | None
    has_conflict: bool
    duplicate: bool
    authored_policy_version: str | None = None
    approved: bool = False


def require_pending(
    pending: bool, version: str, expected: str, operation: str = "reviewing"
) -> None:
    if not pending or version != expected:
        raise KnowledgeDecisionRejected(
            f"Draft changed or already decided. Reload before {operation}."
        )


@dataclass(frozen=True)
class DraftContent:
    title: str | None
    question: str | None
    guidance: str

    def normalize(
        self, default_title: str, original_question: str | None
    ) -> "DraftContent":
        """Drop a title or question that's just the default, so only real edits are kept."""
        return DraftContent(
            None if self.title == default_title else self.title,
            None if self.question == original_question else self.question,
            self.guidance,
        )

    def changes_guidance(self, earlier: "DraftContent") -> bool:
        """Whether the edit changes what Agents are told. A new title doesn't."""
        return (self.question, self.guidance) != (earlier.question, earlier.guidance)


def verified_attachment(key, answer, edited_question, title, url, quote):
    """Check a source a Manager attaches before approving.

    It needs an http(s) URL without login details, a title, and a quote that
    matches the guideline for this draft.
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        raise KnowledgeDecisionRejected(
            "Enter a valid verification source URL."
        ) from None
    reference = {"title": title.strip(), "url": url, "quote": quote.strip()}
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or not reference["title"]
        or pinned_draft_reference(key, answer, edited_question, reference) is None
    ):
        raise KnowledgeDecisionRejected(
            "Attach the exact quotation from the applicable independent guideline."
        )
    return reference


def automatically_approves(
    agreement: tuple[int, int],
    settings: AgreementSettings,
    *,
    pending: bool,
    duplicate: bool,
    has_conflict: bool,
    manager_changed: bool,
    disputed: bool,
) -> bool:
    """Whether an import can approve the draft without a Manager.

    Enough calls have to agree, and anything a Manager changed or that's in
    question (a duplicate, a conflict, a disputed topic) waits for review.
    """
    support, total = agreement
    return (
        pending
        and not duplicate
        and not has_conflict
        and not manager_changed
        and not disputed
        and 0 < support <= total
        and agrees(support, total, settings)
    )


def validate_decision(draft: DraftDecisionState, decision: KnowledgeInput):
    """Check a Manager's decision against the draft before anything is saved.

    Approving needs the current Memoria-authored policy version or the stored
    source URL, and no open conflict or duplicate. Rejecting needs a reason.
    Unapproving only works on an approved draft.
    """
    if decision.outcome == "unapproved":
        if not draft.approved or decision.version != draft.version:
            raise KnowledgeDecisionRejected(
                "Draft changed or is no longer approved. Reload before reviewing."
            )
        return
    require_pending(draft.pending, draft.version, decision.version)
    if decision.outcome == "approved":
        reference = draft.reference
        if decision.authored_policy_version is not None:
            if (
                decision.authored_policy_version != draft.authored_policy_version
                or decision.verified_reference_url is not None
                or reference is not None
            ):
                raise KnowledgeDecisionRejected(
                    "The Memoria-authored policy version has changed. Reload before approving."
                )
        elif (
            not reference
            or urlparse(reference.get("url", "")).scheme not in {"http", "https"}
            or reference["url"] != decision.verified_reference_url
        ):
            raise KnowledgeDecisionRejected(
                "Check the stored authoritative reference before approval."
            )
        if draft.has_conflict or draft.duplicate:
            raise KnowledgeDecisionRejected(
                "Resolve the draft's conflict or duplicate before approval."
            )
    elif decision.outcome == "rejected":
        if not decision.reason or not decision.reason.strip():
            raise KnowledgeDecisionRejected("A rejection reason is required.")
    else:
        raise KnowledgeDecisionRejected("Unknown decision.")


def require_approver(
    can_approve: bool, member_organization: int, record_organization: int
):
    if not can_approve:
        raise PermissionError("Manager role required for knowledge approval")
    if member_organization != record_organization:
        raise PermissionError("Knowledge approval must stay within one organization")
