from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError

from backend.frameworks.data_access.knowledge_health import settle_topic_dispute
from backend.frameworks.database.models import (
    DraftStatus,
    KnowledgeConflict,
    KnowledgeDraft,
    KnowledgeEntry,
    KnowledgeReview,
    Organization,
    OrganizationMembership,
    ReviewAction,
    Topic,
    User,
    UserRole,
)

NOW = datetime(2026, 11, 17, 12, tzinfo=UTC)


@pytest.fixture
async def health(session):
    org = Organization(slug="health", name="Health")
    topic = Topic(organization=org, source_dataset="test", name="Delivery")
    manager = OrganizationMembership(
        organization=org,
        user=User(external_id="health-manager", display_name="Manager"),
        role=UserRole.MANAGER,
    )
    original = KnowledgeDraft(
        organization=org,
        topic=topic,
        answer_text="Old policy",
        status=DraftStatus.APPROVED,
    )
    entry = KnowledgeEntry(
        organization=org,
        topic=topic,
        answer_text="Old policy",
        approved_review=KnowledgeReview(
            organization=org,
            draft=original,
            reviewer_membership=manager,
            action=ReviewAction.APPROVED,
            reviewed_at=NOW,
        ),
    )
    draft = KnowledgeDraft(
        organization=org,
        topic=topic,
        answer_text="New policy",
        supporting_conversations=[],
    )
    session.add_all([entry, draft])
    await session.flush()
    conflict = KnowledgeConflict(
        organization_id=org.id,
        source_key="delivery",
        kind="conflict",
        status="possible_conflict",
        explanation="Policies disagree",
        draft_id=draft.id,
        other_entry_id=entry.id,
    )
    session.add(conflict)
    await session.flush()
    return topic, conflict


async def test_settling_clears_a_dispute_only_without_open_conflicts(session, health):
    topic, conflict = health
    topic.disputed = True
    await settle_topic_dispute(session, topic)
    assert topic.disputed
    conflict.lifecycle_status = "resolved"
    conflict.resolved_at = NOW
    await session.flush()
    await settle_topic_dispute(session, topic)
    assert not topic.disputed


async def test_invalid_conflict_lifecycle_is_rejected(session, health):
    _, conflict = health
    conflict.lifecycle_status = "resolved"
    with pytest.raises(IntegrityError):
        await session.flush()
