"""Build and seed a single prepared ABCD conversation for integration tests."""

from ml.abcd import MASKING_VERSION, MIT_NOTICE, _source_metadata, prepare_conversation

from backend.frameworks.data_access.assessment_storage import validate_prepared
from backend.frameworks.database.models import Conversation, Speaker, Turn


def prepared_evidence(record, *, split="train"):
    return {
        "schema_version": 1,
        "source": _source_metadata(),
        "masking_version": MASKING_VERSION,
        "conversations": [prepare_conversation(record, split=split, index=0)],
        "licence": {"name": "MIT", "notice": MIT_NOTICE},
    }


async def seed_prepared_conversation(session, agent, evidence):
    source = validate_prepared(evidence)
    speakers = {
        "agent": Speaker.AGENT,
        "customer": Speaker.CUSTOMER,
        "action": Speaker.SYSTEM_ACTION,
    }
    conversation = Conversation(
        organization_id=agent.organization_id,
        agent_id=agent.id,
        source_dataset="ABCD",
        original_id=source["id"],
        channel="text",
        canonical_evidence=evidence,
        source_fields={},
        turns=[
            Turn(
                line_number=event["turn_id"],
                speaker=speakers[event["speaker"]],
                text=event["text"],
            )
            for event in source["events"]
        ],
    )
    session.add(conversation)
    await session.flush()
    return conversation
