"""When knowledge needs attention: recent support, staleness and disputes.

Plain rules with no database. The SQL code in
``frameworks/data_access/knowledge_health.py`` loads the facts and applies them.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class HealthLimits:
    # Calls older than this many days no longer count as recent support.
    recent_call_days: int = 30
    # An approved entry is stale this many days after approval or confirmation.
    stale_entry_days: int = 60
    # Distinct recent calls a stored conflict needs before it is reported.
    conflict_threshold: int = 5

    def __post_init__(self) -> None:
        if (
            min(self.recent_call_days, self.stale_entry_days, self.conflict_threshold)
            < 1
        ):
            raise ValueError("knowledge health limits must be at least 1")


DEFAULT_LIMITS = HealthLimits()


def conflict_threshold(draft_threshold: int, override: int | None = None) -> int:
    """Half the calls a draft needs, rounded up, unless set explicitly."""
    if override is not None:
        return override
    return (draft_threshold + 1) // 2


def recent_calls_since(now: datetime, limits: HealthLimits) -> datetime:
    """The earliest call time that still counts as recent support."""
    return now - timedelta(days=limits.recent_call_days)


def stale_before(now: datetime, limits: HealthLimits) -> datetime:
    """Entries last approved or confirmed before this time are stale."""
    return now - timedelta(days=limits.stale_entry_days)


def require_open_conflict(has_open_conflict: bool) -> None:
    """A topic can only be marked disputed while one of its conflicts is open."""
    if not has_open_conflict:
        raise ValueError("Topic has no open conflict")


def still_disputed(open_conflicts: int) -> bool:
    """A dispute lasts until the topic's last open conflict is resolved."""
    return open_conflicts > 0
