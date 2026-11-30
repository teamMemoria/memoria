"""The general check rules, without a transcript or a database."""

import pytest

from backend.entities.checks import CheckOutcome, combine_findings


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
