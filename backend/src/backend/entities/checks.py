"""General rules for evidence checks, the same for every dataset.

A recognizer (for example ``interface_adapters/abcd``) finds the turns and
records in a transcript. These rules decide what that evidence means.
"""

from collections.abc import Sequence
from enum import StrEnum
from typing import Any


class CheckOutcome(StrEnum):
    # The evidence shows the agent did what the check asks.
    SUPPORTED = "supported"
    # The evidence shows the agent did not.
    BREACH = "breach"
    # The check does not apply to this call.
    NOT_APPLICABLE = "not-applicable"
    # The evidence is not enough to decide. Never a guess either way.
    UNRESOLVED = "unresolved"


# (outcome, reason, citations): what one recognizer found for one check.
Finding = tuple[str, str, list[Any]]


def combine_findings(findings: Sequence[Finding]) -> Finding:
    """One finding for a check that several recognizers looked at.

    If they agree, keep their outcome with every reason and citation once. If
    they disagree, the check is unresolved: no recognizer overrules another.
    """
    if not findings:
        raise ValueError("combine_findings needs at least one finding")
    if len(findings) == 1:
        return findings[0]
    outcomes = {outcome for outcome, _, _ in findings}
    reasons = " ".join(dict.fromkeys(reason for _, reason, _ in findings))
    citations = []
    for _, _, evidence in findings:
        for citation in evidence:
            if citation not in citations:
                citations.append(citation)
    if len(outcomes) == 1:
        return findings[0][0], reasons, citations
    return (
        CheckOutcome.UNRESOLVED,
        f"The applicable guideline checks disagree. {reasons}",
        citations,
    )


def recorded_action(
    request: dict, response: dict, record: dict | None, outcome: str, reason: str
) -> Finding | None:
    """A promised action counts only when a matching action record follows the request.

    ``record`` is the action the recognizer matched, or ``None``. Without it, or
    if it comes before the request, this rule has nothing to say about the call.
    """
    if record is None or record["turn_id"] <= request["turn_id"]:
        return None
    turns = sorted([request, response, record], key=lambda turn: turn["turn_id"])
    return outcome, reason, turns


def policy_claim(
    reason: str, turns: list, reference: Any | None, missing_reference: str
) -> Finding:
    """A policy claim is supported only with an approved reference to cite.

    Without one the claim is unresolved, whatever the transcript says: the
    agent may be right, but nothing approved shows it.
    """
    if reference is None:
        return CheckOutcome.UNRESOLVED, missing_reference, turns
    return CheckOutcome.SUPPORTED, reason, [*turns, reference]
