"""Check that recurring replies are reviewable evidence only."""

from datetime import UTC, datetime, timedelta

from backend.entities.inferred_knowledge import AgreementSettings
from backend.entities.policies import PROMO_PREFIX, VERIFIED_PROMO_KEY
from backend.interface_adapters.drafts import draft_candidates


def test_recurring_questions_preserve_each_variant_and_require_exact_evidence():
    conversations = [
        {
            "id": str(i),
            "transcript_version": f"version-{i}",
            "events": [
                {
                    "turn_id": 1,
                    "speaker": "customer",
                    "text": "What is the return period?",
                },
                {"turn_id": 2, "speaker": "agent", "text": answer},
                {"turn_id": 3, "speaker": "action", "text": "Use 90 days."},
            ],
        }
        for i, answer in [(1, "Thirty days."), (2, "Sixty days.")]
    ]
    candidate = {
        "category": "return",
        "question": "What is the return period?",
        "occurrences": [
            {
                "abcd_id": c["id"],
                "source_version": c["transcript_version"],
                "observations": [
                    [e["turn_id"], e["speaker"], e["text"]] for e in c["events"]
                ],
            }
            for c in conversations
        ],
    }
    settings = AgreementSettings(min_calls=2, conflict_calls=1)
    results = draft_candidates("org", conversations, settings, [candidate])
    first, second = results["drafts"]
    assert all(
        draft["status"] == "draft"
        and not draft["audit_eligible"]
        and not draft["trusted"]
        for draft in (first, second)
    )
    assert {
        tuple(p["quote"] for p in draft["answer_passages"]) for draft in (first, second)
    } == {("Thirty days.",), ("Sixty days.",)}
    assert len(results["conflicts"]["possible_conflicts"]) == 1
    assert (
        draft_candidates("org", list(reversed(conversations)), settings, [candidate])
        == results
    )
    candidate["occurrences"][0]["observations"][1][2] = "An invented quote"
    assert not draft_candidates("org", conversations, settings, [candidate])["drafts"]


def promo_drafts(days, dated=False):
    start = datetime(2026, 1, 5, tzinfo=UTC)
    conversations = [
        {
            "id": str(i),
            "transcript_version": f"version-{i}",
            **({"started_at": start + timedelta(hours=i)} if dated else {}),
            "events": [
                {
                    "turn_id": 1,
                    "speaker": "customer",
                    "text": "How long are standard promo codes valid?",
                },
                {
                    "turn_id": 2,
                    "speaker": "agent",
                    "text": f"Standard promo codes expire after {value} days.",
                },
            ],
        }
        for i, value in enumerate(days)
    ]
    results = draft_candidates("org", conversations, AgreementSettings())
    drafts = {
        d["draft_id"]: d
        for d in results["drafts"]
        if d["draft_id"].startswith(PROMO_PREFIX)
    }
    return drafts, results["conflicts"]["possible_conflicts"]


def test_only_the_answer_most_calls_agree_on_becomes_a_draft():
    drafts, conflicts = promo_drafts([7] * 8 + [30] * 2)
    assert list(drafts) == [VERIFIED_PROMO_KEY]
    assert drafts[VERIFIED_PROMO_KEY]["agreement"] == (8, 10)
    assert conflicts == []


def test_a_real_split_drafts_every_answer_with_a_conflict():
    drafts, conflicts = promo_drafts([7] * 5 + [30] * 5)
    assert set(drafts) == {VERIFIED_PROMO_KEY, PROMO_PREFIX + "30"}
    assert all("agreement" not in d for d in drafts.values())
    assert [{c["a"]["draft_id"], c["b"]["draft_id"]} for c in conflicts] == [
        set(drafts)
    ]


def test_an_answer_that_took_over_recently_is_drafted_on_its_own():
    drafts, conflicts = promo_drafts([7] * 100 + [30] * 20, dated=True)
    assert list(drafts) == [PROMO_PREFIX + "30"]
    draft = drafts[PROMO_PREFIX + "30"]
    support, total = draft["agreement"]
    # Only the calls since the change count, not the 100 older ones.
    assert support == 20 and total < 40
    assert draft["changed_at"].startswith("2026-01-")
    assert len(draft["answer_passages"]) == 20
    assert conflicts == []


def test_without_dates_every_call_still_counts():
    drafts, _ = promo_drafts([7] * 100 + [30] * 20)
    assert list(drafts) == [VERIFIED_PROMO_KEY]
    assert drafts[VERIFIED_PROMO_KEY]["agreement"] == (100, 120)
    assert "changed_at" not in drafts[VERIFIED_PROMO_KEY]
