"""The knowledge-health rules on their own, without a database."""

from datetime import UTC, datetime

import pytest

from backend.core.config import Settings
from backend.entities.knowledge_health import (
    HealthLimits,
    conflict_threshold,
    recent_calls_since,
    require_open_conflict,
    stale_before,
    still_disputed,
)

NOW = datetime(2026, 11, 17, 12, tzinfo=UTC)


def test_the_conflict_threshold_is_half_the_draft_threshold_rounded_up():
    assert conflict_threshold(10) == 5
    assert conflict_threshold(11) == 6
    assert conflict_threshold(1) == 1


def test_an_explicit_conflict_threshold_wins():
    assert conflict_threshold(10, override=2) == 2


def test_recent_support_and_staleness_count_back_from_now():
    limits = HealthLimits(recent_call_days=30, stale_entry_days=60)
    assert recent_calls_since(NOW, limits) == datetime(2026, 10, 18, 12, tzinfo=UTC)
    assert stale_before(NOW, limits) == datetime(2026, 9, 18, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    "values",
    [
        {"recent_call_days": 0},
        {"stale_entry_days": 0},
        {"conflict_threshold": 0},
    ],
)
def test_limits_must_be_at_least_one(values):
    with pytest.raises(ValueError, match="at least 1"):
        HealthLimits(**values)


def test_a_topic_needs_an_open_conflict_to_be_disputed():
    require_open_conflict(True)
    with pytest.raises(ValueError, match="no open conflict"):
        require_open_conflict(False)


def test_a_dispute_lasts_until_the_last_open_conflict_closes():
    assert still_disputed(2)
    assert still_disputed(1)
    assert not still_disputed(0)


def test_settings_build_the_limits():
    settings = Settings(
        _env_file=None,
        knowledge_draft_threshold=11,
        knowledge_recent_call_days=14,
        knowledge_stale_entry_days=45,
    )
    assert settings.knowledge_health_limits == HealthLimits(
        recent_call_days=14, stale_entry_days=45, conflict_threshold=6
    )
