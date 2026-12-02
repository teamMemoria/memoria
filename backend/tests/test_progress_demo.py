"""Opt-in synthetic progress records persist without changing imported data."""

from datetime import UTC, datetime

from sqlalchemy import func, select

from backend.data.seed_progress_demo import seed_progress_demo
from backend.entities.results import FindingCategory, FindingResult
from backend.frameworks.database.models import (
    Audit,
    Conversation,
    Finding,
    Organization,
    Topic,
    User,
)
from tests.database_seed import seed


async def test_seed_is_idempotent_and_does_not_modify_existing_conversations(session):
    existing = await seed(session)
    original_topic, original_date = (
        existing.assessed.topic_id,
        existing.assessed.synthetic_started_at,
    )
    first = await seed_progress_demo(session)
    second = await seed_progress_demo(session)
    assert first.created_conversations == 18
    assert second.created_conversations == 0
    reloaded = await session.get(Conversation, existing.assessed.id)
    assert (reloaded.topic_id, reloaded.synthetic_started_at) == (
        original_topic,
        original_date,
    )
    assert first.organization_slug == "progress-demo"
    assert first.agent_id == "demo-progress-agent"
    assert (
        await session.scalar(select(User).where(User.external_id == first.agent_id))
    ).display_name.endswith("(synthetic)")
    organization_id = await session.scalar(
        select(Organization.id).where(Organization.slug == first.organization_slug)
    )
    conversations = list(
        await session.scalars(
            select(Conversation).where(Conversation.organization_id == organization_id)
        )
    )
    assert len(conversations) == 18
    assert all(item.source_fields["synthetic"] is True for item in conversations)
    assert all(item.conversation_date is None for item in conversations)
    assert all(item.source_dataset == "memoria-progress-demo" for item in conversations)


async def test_persisted_procedure_counts_match_hand_calculated_demo_and_have_evidence(
    session,
):
    result = await seed_progress_demo(session)
    org_id = await session.scalar(
        select(Organization.id).where(Organization.slug == result.organization_slug)
    )
    rows = await session.execute(
        select(Topic.name, Finding.result, func.count())
        .select_from(Conversation)
        .join(Topic)
        .join(Audit)
        .join(Finding)
        .where(
            Conversation.organization_id == org_id,
            Conversation.agent_id == result.agent_key,
            Conversation.synthetic_started_at >= datetime(2026, 11, 1, tzinfo=UTC),
            Conversation.synthetic_started_at < datetime(2026, 11, 15, tzinfo=UTC),
            Finding.category == FindingCategory.PROCEDURE,
        )
        .group_by(Topic.name, Finding.result)
    )
    assert {(name, outcome): count for name, outcome, count in rows} == {
        ("Billing", FindingResult.PASS): 1,
        ("Billing", FindingResult.NEEDS_WORK): 3,
        ("Billing", FindingResult.CANNOT_ASSESS): 2,
        ("Account", FindingResult.PASS): 3,
    }
    later = await session.execute(
        select(Finding.result, func.count())
        .select_from(Conversation)
        .join(Audit)
        .join(Finding)
        .where(
            Conversation.agent_id == result.agent_key,
            Conversation.synthetic_started_at >= datetime(2026, 11, 15, tzinfo=UTC),
            Conversation.synthetic_started_at < datetime(2026, 11, 29, tzinfo=UTC),
            Finding.category == FindingCategory.PROCEDURE,
        )
        .group_by(Finding.result)
    )
    assert dict(later.all()) == {FindingResult.PASS: 4, FindingResult.NEEDS_WORK: 1}
    from sqlalchemy.orm import selectinload

    findings = list(
        await session.scalars(
            select(Finding)
            .where(Finding.organization_id == org_id)
            .options(selectinload(Finding.evidence))
        )
    )
    assert len(findings) == 68
    assert all(
        item.evidence and item.feedback.startswith("Synthetic") for item in findings
    )
    assert all(
        item.suggestion for item in findings if item.result == FindingResult.NEEDS_WORK
    )


async def test_demo_profile_is_discoverable_only_in_development_not_public_allowlist(
    session,
):
    from backend.data.demo_profiles import demo_profile_ids
    from backend.frameworks.data_access.database import DatabaseIdentityProvider
    from tests.database_seed import sessions_for

    result = await seed_progress_demo(session)
    identity = await DatabaseIdentityProvider(sessions_for(session)).resolve(
        result.agent_id, None
    )
    assert identity.organization_id == "progress-demo"
    assert result.agent_id not in demo_profile_ids()


async def test_seed_preserves_existing_authored_demo_changes_on_rerun(session):
    await seed_progress_demo(session)
    finding = await session.scalar(
        select(Finding)
        .join(Audit)
        .join(Conversation)
        .where(
            Conversation.source_dataset == "memoria-progress-demo",
            Conversation.original_id == "earlier-billing-1",
        )
    )
    finding.feedback = "Synthetic manually reviewed demo feedback"
    await session.flush()
    result = await seed_progress_demo(session)
    await session.refresh(finding)
    assert finding.feedback == "Synthetic manually reviewed demo feedback"
    assert result.created_conversations == 0


async def test_seed_rejects_reserved_organization_collision(session):
    import pytest

    session.add(Organization(slug="progress-demo", name="Unrelated organization"))
    await session.flush()
    with pytest.raises(ValueError, match="unrelated data"):
        await seed_progress_demo(session)


def test_command_rejects_nonlocal_environment_before_database_access(monkeypatch):
    import pytest

    from backend.core.config import Settings
    from backend.data.seed_progress_demo import main

    monkeypatch.setattr(
        "backend.core.config.get_settings", lambda: Settings(app_env="production")
    )
    monkeypatch.setattr("sys.argv", ["seed-progress-demo"])
    with pytest.raises(SystemExit) as exit:
        main()
    assert exit.value.code == 2


async def test_seed_requires_migrations_before_creating_records(session):
    import pytest
    from sqlalchemy import delete

    from backend.frameworks.database.models import EvaluationForm

    await session.execute(delete(EvaluationForm))
    with pytest.raises(ValueError, match="Migrate"):
        await seed_progress_demo(session)


async def test_seed_rejects_existing_identity_from_another_organization(session):
    import pytest

    session.add(User(external_id="demo-progress-agent", display_name="Existing person"))
    await session.flush()
    with pytest.raises(ValueError, match="Reserved synthetic identity"):
        await seed_progress_demo(session)
