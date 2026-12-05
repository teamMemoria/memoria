"""The knowledge-health rules on their own, without a database."""

import pytest
from pydantic import ValidationError

from backend.core.config import Settings
from backend.entities.knowledge_health import conflict_threshold, still_disputed


def test_the_conflict_threshold_is_half_the_draft_threshold_rounded_up():
    assert conflict_threshold(10) == 5
    assert conflict_threshold(11) == 6
    assert conflict_threshold(1) == 1


def test_an_explicit_conflict_threshold_wins():
    assert conflict_threshold(10, override=2) == 2


def test_a_dispute_lasts_until_the_last_open_conflict_closes():
    assert still_disputed(2)
    assert still_disputed(1)
    assert not still_disputed(0)


def test_settings_derive_or_override_the_conflict_threshold(monkeypatch):
    settings = Settings(_env_file=None)
    assert (
        settings.knowledge_draft_threshold,
        settings.knowledge_conflict_threshold,
    ) == (10, 5)
    monkeypatch.setenv("KNOWLEDGE_DRAFT_THRESHOLD", "11")
    assert Settings(_env_file=None).knowledge_conflict_threshold == 6
    monkeypatch.setenv("KNOWLEDGE_CONFLICT_THRESHOLD_OVERRIDE", "3")
    assert Settings(_env_file=None).knowledge_conflict_threshold == 3
    with pytest.raises(ValidationError):
        Settings(_env_file=None, knowledge_conflict_threshold_override=0)
