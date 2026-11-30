"""The general check rules, without a transcript or a database."""

import pytest

from backend.entities.checks import (
    CheckOutcome,
    combine_findings,
    policy_claim,
    recorded_action,
)


def test_outcomes_keep_the_names_the_reports_use():
    assert {outcome.value for outcome in CheckOutcome} == {
        "supported",
        "breach",
        "not-applicable",
        "unresolved",
    }


def test_one_finding_is_kept_as_it_is():
    finding = ("supported", "Asked and answered.", [1, 2])
    assert combine_findings([finding]) is finding


def test_agreeing_findings_keep_their_outcome_and_merge_the_evidence():
    outcome, reason, citations = combine_findings(
        [
            ("breach", "Wrong fee.", [1, 2]),
            ("breach", "No waiver.", [2, 3]),
            ("breach", "Wrong fee.", [3]),
        ]
    )
    assert outcome == CheckOutcome.BREACH
    assert reason == "Wrong fee. No waiver."
    assert citations == [1, 2, 3]


def test_disagreeing_findings_are_unresolved_not_a_guess():
    outcome, reason, citations = combine_findings(
        [("supported", "Fee waived.", [1]), ("breach", "Fee charged.", [2])]
    )
    assert outcome == CheckOutcome.UNRESOLVED
    assert reason.startswith("The applicable guideline checks disagree.")
    assert citations == [1, 2]


def test_combining_nothing_is_a_mistake():
    with pytest.raises(ValueError):
        combine_findings([])


REQUEST = {"turn_id": 3, "speaker": "customer"}
RESPONSE = {"turn_id": 4, "speaker": "agent"}


def test_a_promised_action_needs_a_matching_record():
    assert recorded_action(REQUEST, RESPONSE, None, "supported", "Refunded.") is None


def test_a_record_before_the_request_does_not_count():
    early = {"turn_id": 2, "speaker": "action"}
    assert recorded_action(REQUEST, RESPONSE, early, "supported", "Refunded.") is None


def test_a_matching_record_cites_request_reply_and_record_in_order():
    record = {"turn_id": 6, "speaker": "action"}
    outcome, reason, turns = recorded_action(
        REQUEST, RESPONSE, record, "supported", "Refunded."
    )
    assert (outcome, reason) == ("supported", "Refunded.")
    assert [turn["turn_id"] for turn in turns] == [3, 4, 6]


def test_a_policy_claim_without_an_approved_reference_is_unresolved():
    outcome, reason, citations = policy_claim(
        "Matches policy.", [REQUEST], None, "No approved policy to check against."
    )
    assert outcome == CheckOutcome.UNRESOLVED
    assert reason == "No approved policy to check against."
    assert citations == [REQUEST]


def test_a_policy_claim_with_a_reference_is_supported_and_cites_it():
    reference = {"kind": "reference", "id": 7}
    outcome, reason, citations = policy_claim(
        "Matches policy.", [REQUEST, RESPONSE], reference, "unused"
    )
    assert outcome == CheckOutcome.SUPPORTED
    assert reason == "Matches policy."
    assert citations == [REQUEST, RESPONSE, reference]
