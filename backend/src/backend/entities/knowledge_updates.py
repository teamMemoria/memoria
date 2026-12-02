"""When an import may replace an approved answer, and how a Manager reviews it."""

from typing import Literal

from backend.entities.knowledge import KnowledgeDecisionRejected

UpdateChoice = Literal["kept", "reverted"]


def may_replace(approved_elsewhere: bool, calls_changed: bool) -> bool:
    """Whether an import can publish over a different approved answer.

    Only when the calls show the answer changed. Otherwise two answers to the
    same question could both end up approved.
    """
    return not approved_elsewhere or calls_changed


def require_reviewable(
    open_update: bool, approved: bool, version: str, expected: str
) -> None:
    """A Manager keeps or reverts an open update on an answer that's still in use.

    `expected` is the version the Manager saw, so nothing changed under them.
    """
    if not open_update or not approved or version != expected:
        raise KnowledgeDecisionRejected(
            "This update changed or was already reviewed. Reload before reviewing."
        )
