"""Opt-in local progress demo, independent of corpora and scoring engines.

From backend/: MEMORIA_APP_ENV=development uv run seed-progress-demo
Uses DATABASE_URL. Migrate first. Creates only the reserved progress-demo
organization and synthetic profiles/records. Re-runs preserve existing records,
including review decisions. It never changes the hosted profile allowlist.
"""

import argparse
import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.entities.results import FindingCategory, FindingResult, Speaker
from backend.frameworks.database.models import (
    Agent,
    Audit,
    Conversation,
    EvaluationForm,
    EvaluationFormVersion,
    Finding,
    Organization,
    OrganizationMembership,
    Topic,
    Turn,
    User,
    UserRole,
)
from backend.frameworks.database.session import script_session

ORGANIZATION = "progress-demo"
DATASET = "memoria-progress-demo"
AGENT_ID = "demo-progress-agent"
ORGANIZATION_NAME = "Progress demonstration (synthetic)"


@dataclass(frozen=True)
class ProgressDemoResult:
    organization_slug: str
    agent_id: str
    agent_key: int
    created_conversations: int


async def _agent(
    session: AsyncSession, organization: Organization, suffix: str, name: str
) -> Agent:
    external_id = f"demo-progress-{suffix}"
    agent = await session.scalar(
        select(Agent).where(
            Agent.organization_id == organization.id, Agent.external_id == external_id
        )
    )
    if agent is None:
        agent = Agent(
            organization_id=organization.id, external_id=external_id, name=name
        )
        session.add(agent)
        await session.flush()
    user = await session.scalar(select(User).where(User.external_id == external_id))
    if user is None:
        user = User(external_id=external_id, display_name=name)
        session.add(user)
        await session.flush()
        session.add(
            OrganizationMembership(
                organization_id=organization.id,
                user_id=user.id,
                role=UserRole.AGENT,
                agent_id=agent.id,
            )
        )
    else:
        member = await session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization.id,
                OrganizationMembership.user_id == user.id,
            )
        )
        if (
            member is None
            or member.role is not UserRole.AGENT
            or member.agent_id != agent.id
        ):
            raise ValueError(
                f"Reserved synthetic identity already exists: {external_id}"
            )
    return agent


def _cases():
    p, n, c = FindingResult.PASS, FindingResult.NEEDS_WORK, FindingResult.CANNOT_ASSESS
    for window, day, groups in [
        ("earlier", 3, [("Billing", [p, n, n, n, c, c]), ("Account", [p, p, p])]),
        ("later", 18, [("Billing", [p, p, p, n]), ("Account", [p])]),
    ]:
        for topic, outcomes in groups:
            for index, outcome in enumerate(outcomes):
                yield (
                    f"{window}-{topic.lower()}-{index + 1}",
                    topic,
                    datetime(2026, 11, day + index, 12, tzinfo=UTC),
                    outcome,
                    window,
                )
    yield "processing", None, datetime(2026, 11, 28, 12, tzinfo=UTC), None, "later"
    yield "undated", "Billing", None, p, "undated"
    yield (
        "cannot-only",
        "Billing",
        datetime(2026, 12, 1, 12, tzinfo=UTC),
        c,
        "cannot-only",
    )
    yield (
        "other-agent",
        "Billing",
        datetime(2026, 11, 7, 12, tzinfo=UTC),
        p,
        "other-agent",
    )


async def seed_progress_demo(session: AsyncSession) -> ProgressDemoResult:
    """Create missing authored demo rows. The caller owns the transaction."""
    # Serialize concurrent invocations without locking any application records.
    await session.execute(text("SELECT pg_advisory_xact_lock(1682026)"))
    version_id = await session.scalar(
        select(EvaluationFormVersion.id)
        .join(EvaluationForm)
        .where(
            EvaluationForm.name == "Default quality form",
            EvaluationFormVersion.version_number == 1,
        )
    )
    if version_id is None:
        raise ValueError("Migrate the database before seeding progress demo records.")
    org = await session.scalar(
        select(Organization).where(Organization.slug == ORGANIZATION)
    )
    if org is None:
        org = Organization(slug=ORGANIZATION, name=ORGANIZATION_NAME)
        session.add(org)
        await session.flush()
    elif org.name != ORGANIZATION_NAME:
        raise ValueError(
            "The reserved progress-demo organization already contains unrelated data."
        )
    agent = await _agent(session, org, "agent", "Progress Agent (synthetic)")
    other = await _agent(session, org, "other", "Other Progress Agent (synthetic)")
    topics = {}
    for name in ("Billing", "Account", "No conversations"):
        topic = await session.scalar(
            select(Topic).where(
                Topic.organization_id == org.id,
                Topic.source_dataset == DATASET,
                Topic.name == name,
            )
        )
        if topic is None:
            topic = Topic(
                organization_id=org.id,
                source_dataset=DATASET,
                name=name,
                description="Synthetic progress demonstration topic",
            )
            session.add(topic)
            await session.flush()
        topics[name] = topic.id
    existing = set(
        await session.scalars(
            select(Conversation.original_id).where(
                Conversation.organization_id == org.id,
                Conversation.source_dataset == DATASET,
            )
        )
    )
    created = 0
    for original_id, topic, when, outcome, window in _cases():
        if original_id in existing:
            continue
        turns = [
            Turn(
                line_number=1,
                speaker=Speaker.CUSTOMER,
                text="Synthetic customer: please check the example account.",
            ),
            Turn(
                line_number=2,
                speaker=Speaker.SYSTEM_ACTION,
                text="Synthetic action: example account checked.",
            ),
            Turn(
                line_number=3,
                speaker=Speaker.AGENT,
                text="Synthetic agent: the example check is complete.",
            ),
        ]
        conversation = Conversation(
            organization_id=org.id,
            agent_id=other.id if window == "other-agent" else agent.id,
            topic_id=topics.get(topic),
            source_dataset=DATASET,
            original_id=original_id,
            channel="chat",
            conversation_date=None,
            synthetic_started_at=when,
            source_fields={
                "synthetic": True,
                "purpose": "Agent daily progress demo",
                "version": 1,
            },
            turns=turns,
        )
        session.add(conversation)
        await session.flush()
        if outcome is not None:
            all_cannot = window == "cannot-only"
            results = {
                FindingCategory.PROCEDURE: outcome,
                FindingCategory.ANSWER_SUPPORT: FindingResult.PASS,
                FindingCategory.COMPLETENESS: FindingResult.PASS
                if window == "earlier"
                else FindingResult.NEEDS_WORK,
                FindingCategory.COMMUNICATION: FindingResult.CANNOT_ASSESS,
            }
            audit = Audit(
                organization_id=org.id,
                conversation_id=conversation.id,
                evaluation_form_version_id=version_id,
                summary="Synthetic hand-authored demonstration findings; no scoring engine ran.",
            )
            session.add(audit)
            await session.flush()
            for category, result in results.items():
                result = FindingResult.CANNOT_ASSESS if all_cannot else result
                session.add(
                    Finding(
                        organization_id=org.id,
                        audit_id=audit.id,
                        category=category,
                        result=result,
                        feedback=f"Synthetic demonstration finding: {result.value}; not a real evaluation.",
                        suggestion="Synthetic example: verify the requested detail."
                        if result == FindingResult.NEEDS_WORK
                        else None,
                        evidence=turns,
                    )
                )
        created += 1
    await session.flush()
    return ProgressDemoResult(ORGANIZATION, AGENT_ID, agent.id, created)


async def run() -> None:
    async with script_session() as session, session.begin():
        result = await seed_progress_demo(session)
    print(
        f"Created {result.created_conversations} synthetic conversations in {result.organization_slug}."
    )
    print(
        f"Local profile: {result.agent_id}. Earlier: 2026-11-01 to 2026-11-14; later: 2026-11-15 to 2026-11-28."
    )


def main() -> None:
    from backend.core.config import get_settings

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.parse_args()
    if not get_settings().dev_identity_enabled:
        parser.error(
            "Use MEMORIA_APP_ENV=development or test for the local synthetic demo."
        )
    asyncio.run(run())


if __name__ == "__main__":
    main()
