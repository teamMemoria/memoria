"""Clear a topic’s dispute after its last open conflict closes."""

from sqlalchemy import func, select

from backend.entities.knowledge_health import still_disputed
from backend.entities.results import ResolutionStatus
from backend.frameworks.database.models import KnowledgeConflict, KnowledgeDraft, Topic


async def _open_conflicts(session, organization_id, topic_id) -> int:
    return await session.scalar(
        select(func.count(KnowledgeConflict.id))
        .join(KnowledgeDraft, KnowledgeDraft.id == KnowledgeConflict.draft_id)
        .where(
            KnowledgeConflict.organization_id == organization_id,
            KnowledgeConflict.lifecycle_status == ResolutionStatus.OPEN,
            KnowledgeDraft.topic_id == topic_id,
        )
    )


async def settle_topic_dispute(session, topic: Topic) -> None:
    """Clear a topic's dispute once it has no open conflict left."""
    if topic.disputed and not still_disputed(
        await _open_conflicts(session, topic.organization_id, topic.id)
    ):
        topic.disputed = False
        await session.flush()
