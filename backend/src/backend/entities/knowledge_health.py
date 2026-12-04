"""Conflict thresholds and dispute rules for knowledge drafts."""


def conflict_threshold(draft_threshold: int, override: int | None = None) -> int:
    """Half the calls a draft needs, rounded up, unless set explicitly."""
    if override is not None:
        return override
    return (draft_threshold + 1) // 2


def still_disputed(open_conflicts: int) -> bool:
    """A dispute lasts until the topic's last open conflict is resolved."""
    return open_conflicts > 0
