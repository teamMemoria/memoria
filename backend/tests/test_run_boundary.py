"""Run status and command wiring use neutral contracts, including HTTP callers."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from backend.core.config import Settings
from backend.entities.assessments import (
    AlreadyAnalysedError,
    AnalysisRequest,
    AnalysisUnavailableError,
    ParsedReport,
    ReportRejectedError,
    RetryRequiredError,
)
from backend.frameworks.data_access.analysis import AnalysisRunsAdapter
from backend.main import create_app
from backend.use_cases.assessment_runs import (
    AssessmentRunsInteractor,
    AssessmentSaveError,
    ExecuteAssessmentRun,
    RunOutput,
    StartOutput,
    next_attempt,
)
from tests.fixtures.providers import create_fixture_providers


class Repository:
    def __init__(self):
        self.values, self.executed, self.args = [], [], None

    async def runs(self, organization_id, conversation_id):
        return self.values

    async def start(
        self, organization_id, conversation_id, *, requested_by, retry=False
    ):
        self.args = (organization_id, conversation_id, requested_by, retry)
        value = RunOutput(
            1,
            1,
            "queued",
            None,
            None,
            requested_by,
            datetime(2026, 1, 1, tzinfo=UTC),
            None,
            None,
        )
        self.values = [value]
        return StartOutput(value, True)

    async def execute(self, run_id):
        self.executed.append(run_id)


async def test_run_interactor_reports_status_without_database():
    repository = Repository()
    interactor = AssessmentRunsInteractor(repository)
    assert (await interactor.status("org", "call")).status == "not-started"
    start, status = await interactor.start(
        "org", "call", requested_by="manager", retry=True
    )
    assert repository.args == ("org", "call", "manager", True)
    assert status.runs == [start.run] and status.status == "queued"
    await interactor.execute(start.run.id)
    assert repository.executed == [1]


async def test_adapter_detaches_legacy_records():
    record = SimpleNamespace(
        id=1,
        attempt=2,
        status=SimpleNamespace(value="queued"),
        error_code=None,
        error_message=None,
        requested_by=None,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        started_at=None,
        finished_at=None,
    )

    class Service:
        async def runs(self, *args):
            return [record]

    result = (await AnalysisRunsAdapter(Service()).runs("org", "call"))[0]
    record.attempt = 99
    assert type(result) is RunOutput and result.attempt == 2


async def test_http_uses_injected_input_boundary():
    app = create_app(
        providers=create_fixture_providers(), settings=Settings(app_env="test")
    )
    repository = Repository()
    app.state.assessment_runs = AssessmentRunsInteractor(repository)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client,
    ):
        response = await client.post(
            "/api/manager/conversations/C1/analysis",
            headers={"X-Dev-User": "manager-maya-chen"},
            json={"retry": True},
        )
    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    assert repository.executed == [1]


def test_retry_policy_uses_started_at_and_requires_an_explicit_retry():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    stale_after = timedelta(minutes=15)
    latest = RunOutput(
        1,
        1,
        "running",
        None,
        None,
        "manager",
        now - 2 * stale_after,
        now - stale_after,
        None,
    )

    assert (
        next_attempt(
            latest, has_audit=False, now=now, stale_after=stale_after, retry=True
        )
        is None
    )
    now += timedelta(seconds=1)
    assert (
        next_attempt(
            latest, has_audit=False, now=now, stale_after=stale_after, retry=False
        )
        is None
    )
    assert (
        next_attempt(
            latest, has_audit=False, now=now, stale_after=stale_after, retry=True
        )
        == 2
    )
    with pytest.raises(RetryRequiredError):
        next_attempt(
            replace(latest, status="failed"),
            has_audit=False,
            now=now,
            stale_after=stale_after,
            retry=False,
        )


@pytest.mark.parametrize(
    ("processing_status", "assessment_error", "save_error", "failure"),
    [
        ("completed", None, None, None),
        ("partial", None, None, "partial-report"),
        (
            "completed",
            AnalysisUnavailableError("Offline"),
            None,
            "analysis-unavailable",
        ),
        ("completed", ReportRejectedError("bad-report", "Invalid"), None, "bad-report"),
        ("completed", None, AlreadyAnalysedError(), "already-analysed"),
        ("completed", None, AssessmentSaveError(), "save-failed"),
    ],
)
async def test_run_workflow_records_outcomes_without_database(
    processing_status, assessment_error, save_error, failure
):
    request = AnalysisRequest({}, [], [], 1, "2026-01-01", "org")
    report = ParsedReport({}, None, "v1", {"processing_status": processing_status})
    completed = []
    failures = []

    class Assessment:
        async def execute(self, prepared):
            assert prepared is request
            if assessment_error is not None:
                raise assessment_error
            return report

    class RunTransaction:
        async def prepare(self):
            return request

        async def complete(self, prepared, parsed):
            assert prepared is request
            if save_error is not None:
                raise save_error
            completed.append(parsed)

        async def fail(self, code, message, *, partial_report=None):
            assert message
            failures.append((code, partial_report))

    await ExecuteAssessmentRun(Assessment()).execute(RunTransaction())
    assert completed == ([report] if failure is None else [])
    partial = report if processing_status == "partial" else None
    assert failures == ([(failure, partial)] if failure else [])
