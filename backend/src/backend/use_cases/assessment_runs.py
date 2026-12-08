"""Run-management boundary: neutral data, no ORM or HTTP types."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

from backend.entities.assessments import (
    AlreadyAnalysedError,
    AnalysisRequest,
    AnalysisUnavailableError,
    ParsedReport,
    ReportRejectedError,
    require_new_run,
    reuse_active_run,
)
from backend.use_cases.assessments import AssessmentInputBoundary


@dataclass(frozen=True)
class RunOutput:
    id: int
    attempt: int
    status: str
    error_code: str | None
    error_message: str | None
    requested_by: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


def next_attempt(
    latest: RunOutput | None,
    *,
    has_audit: bool,
    now: datetime,
    stale_after: timedelta,
    retry: bool,
) -> int | None:
    """Choose a new attempt number, or reuse the active run."""
    if latest is not None and latest.status in ("queued", "running"):
        stale = now - (latest.started_at or latest.created_at) > stale_after
        if reuse_active_run(True, stale, retry):
            return None
    require_new_run(
        has_audit=has_audit,
        failed=latest is not None and latest.status == "failed",
        retry=retry,
    )
    return latest.attempt + 1 if latest else 1


class AssessmentSaveError(Exception):
    """The storage adapter could not persist the completed assessment."""


class AssessmentRunExecutionDataAccess(Protocol):
    async def prepare(self) -> AnalysisRequest: ...
    async def complete(
        self, request: AnalysisRequest, report: ParsedReport
    ) -> None: ...
    async def fail(
        self, code: str, message: str, *, partial_report: ParsedReport | None = None
    ) -> None: ...


class ExecuteAssessmentRun:
    def __init__(self, assessment: AssessmentInputBoundary):
        self.assessment = assessment

    async def execute(self, run: AssessmentRunExecutionDataAccess) -> None:
        try:
            request = await run.prepare()
            parsed = await self.assessment.execute(request)
        except AnalysisUnavailableError as error:
            await run.fail("analysis-unavailable", str(error))
            return
        except ReportRejectedError as error:
            await run.fail(error.code, error.message)
            return

        report = parsed.assessment_report
        if report is not None and report["processing_status"] != "completed":
            await run.fail(
                "partial-report",
                "Some categories failed; independently valid checks are retained.",
                partial_report=parsed,
            )
            return

        try:
            await run.complete(request, parsed)
        except AlreadyAnalysedError:
            await run.fail(
                "already-analysed",
                "The conversation was analysed while this run was in progress.",
            )
        except AssessmentSaveError:
            await run.fail("save-failed", "The audit could not be saved.")


@dataclass(frozen=True)
class StartOutput:
    run: RunOutput
    created: bool


class RunDataAccess(Protocol):
    async def runs(
        self, organization_id: str, conversation_id: str
    ) -> list[RunOutput]: ...
    async def start(
        self,
        organization_id: str,
        conversation_id: str,
        *,
        requested_by: str | None,
        retry: bool = False,
    ) -> StartOutput: ...
    async def execute(self, run_id: int) -> None: ...


@dataclass(frozen=True)
class RunStatusOutput:
    conversation_id: str
    status: str
    runs: list[RunOutput]


class AssessmentRunsInputBoundary(Protocol):
    async def status(
        self, organization_id: str, conversation_id: str
    ) -> RunStatusOutput: ...
    async def start(
        self,
        organization_id: str,
        conversation_id: str,
        *,
        requested_by: str | None,
        retry: bool = False,
    ) -> tuple[StartOutput, RunStatusOutput]: ...
    async def execute(self, run_id: int) -> None: ...


class AssessmentRunsInteractor:
    def __init__(self, repository: RunDataAccess):
        self.repository = repository

    async def status(
        self, organization_id: str, conversation_id: str
    ) -> RunStatusOutput:
        runs = await self.repository.runs(organization_id, conversation_id)
        return RunStatusOutput(
            conversation_id, runs[0].status if runs else "not-started", runs
        )

    async def start(
        self,
        organization_id: str,
        conversation_id: str,
        *,
        requested_by: str | None,
        retry: bool = False,
    ) -> tuple[StartOutput, RunStatusOutput]:
        started = await self.repository.start(
            organization_id, conversation_id, requested_by=requested_by, retry=retry
        )
        return started, await self.status(organization_id, conversation_id)

    async def execute(self, run_id: int) -> None:
        await self.repository.execute(run_id)
