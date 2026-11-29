"""The stored result vocabulary and its API names come from one table."""

from backend.entities.assessments import RESULTS
from backend.entities.results import (
    OUTCOME_FOR_NAME,
    OUTCOME_NAMES,
    RESULT_FOR_NAME,
    RESULT_NAMES,
    FindingResult,
    ManagerReviewOutcome,
)


def test_every_result_has_one_api_name_and_back():
    assert set(RESULT_NAMES) == set(FindingResult)
    assert {RESULT_FOR_NAME[name] for name in RESULT_NAMES.values()} == set(
        FindingResult
    )


def test_every_outcome_has_one_api_name_and_back():
    assert set(OUTCOME_NAMES) == set(ManagerReviewOutcome)
    for outcome, name in OUTCOME_NAMES.items():
        assert OUTCOME_FOR_NAME[name] is outcome


def test_assessments_read_the_same_table():
    assert RESULTS is RESULT_FOR_NAME


def test_resolution_status_matches_the_database_check():
    from backend.entities.results import ResolutionStatus

    # ck_knowledge_conflicts_lifecycle and ck_feedback_flags_status allow these.
    assert {status.value for status in ResolutionStatus} == {"open", "resolved"}
