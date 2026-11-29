"""Knowledge decisions and imports with injected persistence and execution."""

from collections.abc import Awaitable, Callable
from typing import Protocol, TypeVar

from backend.entities.knowledge import (
    DraftDecisionState,
    KnowledgeInput,
    require_pending,
    validate_decision,
)
from backend.entities.knowledge_import import (
    ImportResult,
    KnowledgePipelineUnavailableError,
    check_output,
)

T = TypeVar("T")


class KnowledgeDataAccess(Protocol[T]):
    async def state(self) -> DraftDecisionState: ...
    async def save(self, decision: KnowledgeInput) -> T: ...
    async def withdraw(self) -> T: ...


class KnowledgeInteractor:
    async def execute(
        self, decision: KnowledgeInput, repository: KnowledgeDataAccess[T]
    ) -> T:
        validate_decision(await repository.state(), decision)
        if decision.outcome == "unapproved":
            return await repository.withdraw()
        return await repository.save(decision)

    async def edit(self, version, content, repository):
        pending, current_version = repository.version_state()
        require_pending(pending, current_version, version, "editing")
        existing, default_title, original_question = repository.content()
        updated = content.normalize(default_title, original_question)
        if updated != existing:
            await repository.save_edit(
                updated, updated.changes_guidance(existing), version
            )


class KnowledgeImportInteractor:
    def __init__(
        self, store: Callable[[str, dict], Awaitable[ImportResult]], run_pipeline
    ):
        self.store = store
        self.run_pipeline = run_pipeline

    async def execute(self, organization_id: str) -> ImportResult:
        try:
            output = await self.run_pipeline(organization_id)
        except KnowledgePipelineUnavailableError:
            raise
        except Exception as error:
            raise KnowledgePipelineUnavailableError(
                f"The knowledge pipeline failed with {type(error).__name__}."
            ) from error
        check_output(organization_id, output)
        return await self.store(organization_id, output)
