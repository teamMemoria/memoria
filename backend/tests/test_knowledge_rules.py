"""Knowledge review rules exercised without a database."""

from dataclasses import replace

import pytest

from backend.entities.inferred_knowledge import AgreementSettings
from backend.entities.knowledge import (
    DraftContent,
    KnowledgeDecisionRejected,
    automatically_approves,
    require_pending,
    verified_attachment,
)
from backend.entities.policies import (
    FAQ_ANSWER,
    FAQ_KEY,
    FAQ_QUOTE,
    FAQ_URL,
    pinned_draft_reference,
    usable_reference,
)


def test_pending_draft_accepts_current_version():
    require_pending(True, "current", "current")


@pytest.mark.parametrize(("pending", "expected"), [(False, "current"), (True, "old")])
def test_edit_requires_a_current_pending_draft(pending, expected):
    with pytest.raises(KnowledgeDecisionRejected, match="Reload before editing"):
        require_pending(pending, "current", expected, "editing")


def test_normalize_stores_overrides_only():
    edit = DraftContent("Returns", "Can I return it?", "Check the return window.")
    assert edit.normalize("Returns", "Can I return it?") == DraftContent(
        None, None, edit.guidance
    )
    assert edit.normalize("Refunds", "Can I get a refund?") == edit


def test_only_question_and_answer_changes_affect_guidance():
    original = DraftContent(None, None, "Check the return window.")
    assert not replace(original, title="Returns").changes_guidance(original)
    assert replace(original, question="Can I return it?").changes_guidance(original)
    assert replace(original, guidance="Verify the return date.").changes_guidance(
        original
    )


AGREEMENT = {
    "pending": True,
    "duplicate": False,
    "has_conflict": False,
    "manager_changed": False,
    "disputed": False,
}
SETTINGS = AgreementSettings(min_calls=10, agreement=0.7)


def test_automatic_approval_accepts_exactly_the_required_agreement():
    assert automatically_approves((7, 10), SETTINGS, **AGREEMENT)


@pytest.mark.parametrize("flag", AGREEMENT)
def test_each_draft_state_can_prevent_automatic_approval(flag):
    state = {**AGREEMENT, flag: not AGREEMENT[flag]}
    assert not automatically_approves((7, 10), SETTINGS, **state)


@pytest.mark.parametrize("agreement", [(6, 10), (9, 9), (0, 0), (11, 10)])
def test_automatic_approval_requires_enough_valid_votes(agreement):
    assert not automatically_approves(agreement, SETTINGS, **AGREEMENT)


FAQ_REFERENCE = {"title": "Publisher FAQ", "url": FAQ_URL, "quote": FAQ_QUOTE}


def test_verified_attachment_strips_title_and_quote():
    assert (
        verified_attachment(
            FAQ_KEY, FAQ_ANSWER, None, " Publisher FAQ ", FAQ_URL, f" {FAQ_QUOTE} "
        )
        == FAQ_REFERENCE
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"url": "https://[broken"},
        {"url": "https://example.test/faq"},
        {"title": "  "},
        {"quote": FAQ_QUOTE + " Extra text."},
        {"edited_question": "What about a different product?"},
    ],
)
def test_attachment_rejects_invalid_source_or_edited_question(changes):
    details = {"key": FAQ_KEY, "answer": FAQ_ANSWER, "edited_question": None}
    with pytest.raises(KnowledgeDecisionRejected):
        verified_attachment(**(details | FAQ_REFERENCE | changes))


def test_usable_reference_requires_the_catalogue_answer_and_exact_source():
    assert usable_reference(FAQ_KEY, FAQ_ANSWER, FAQ_REFERENCE) == FAQ_REFERENCE
    assert usable_reference(FAQ_KEY, FAQ_ANSWER + " Extra guidance.") is None
    assert usable_reference(FAQ_KEY, FAQ_ANSWER, {**FAQ_REFERENCE, "quote": ""}) is None


def test_legacy_reference_requires_explicit_permission_and_unknown_key():
    legacy = {"title": "Old FAQ", "url": "https://example.test/faq"}
    assert usable_reference("old-faq", FAQ_ANSWER, legacy) is None
    assert usable_reference("old-faq", FAQ_ANSWER, legacy, allow_legacy=True) == legacy
    assert usable_reference(FAQ_KEY, FAQ_ANSWER, legacy, allow_legacy=True) is None


def test_pin_is_available_only_for_an_unedited_question():
    pinned = pinned_draft_reference(FAQ_KEY, FAQ_ANSWER, None)
    assert pinned and pinned["url"] == FAQ_URL and pinned["quote"] == FAQ_QUOTE
    assert (
        pinned_draft_reference(FAQ_KEY, FAQ_ANSWER, "Updated question", FAQ_REFERENCE)
        is None
    )
