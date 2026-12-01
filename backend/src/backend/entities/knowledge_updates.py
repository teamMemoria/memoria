"""When an import may replace an approved answer, and how a Manager reviews it."""


def may_replace(approved_elsewhere: bool, calls_changed: bool) -> bool:
    """Whether an import can publish over a different approved answer.

    Only when the calls show the answer changed. Otherwise two answers to the
    same question could both end up approved.
    """
    return not approved_elsewhere or calls_changed
