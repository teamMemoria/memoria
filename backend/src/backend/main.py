import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import Settings
from backend.data.demo_profiles import demo_profile_ids
from backend.errors import ProviderUnavailableError
from backend.frameworks.data_access import agent_progress_queries
from backend.frameworks.data_access.agent_progress import (
    DatabaseAgentProgressDataAccess,
)
from backend.frameworks.data_access.analysis import AnalysisRunsAdapter, AnalysisService
from backend.frameworks.data_access.authored_policies import AuthoredPolicies
from backend.frameworks.data_access.database import create_database_providers
from backend.frameworks.data_access.knowledge_import import KnowledgeImportService
from backend.frameworks.database.session import create_database
from backend.frameworks.demo_scorecards import ArchivedReads, DemoScorecards
from backend.frameworks.http import analysis as analysis_api
from backend.frameworks.http import (
    calls,
    conversations,
    demo,
    knowledge,
    knowledge_review,
    narration,
    progress,
    reviews,
    viewer,
)
from backend.frameworks.http.dependencies import get_db_session
from backend.frameworks.narration import DEFAULT_CACHE
from backend.interface_adapters.demo_profiles import SeededDemoProfiles
from backend.interface_adapters.ports import Providers
from backend.use_cases.assessment_runs import AssessmentRunsInteractor
from backend.use_cases.knowledge import KnowledgeImportInputBoundary
from backend.use_cases.progress import (
    AgentProgressInputBoundary,
    AgentProgressInteractor,
    ManagerProgressInputBoundary,
    ManagerProgressInteractor,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        await app.state.database.close()


def create_app(
    providers: Providers | None = None,
    settings: Settings | None = None,
    analysis: AnalysisService | None = None,
    knowledge_import: KnowledgeImportInputBoundary | None = None,
    agent_progress: AgentProgressInputBoundary | None = None,
    manager_progress: ManagerProgressInputBoundary | None = None,
) -> FastAPI:
    app = FastAPI(title="Call Assist", lifespan=lifespan)
    settings = settings or Settings()
    archive = (
        DemoScorecards(settings.demo_scorecard_file, settings.demo_narration_directory)
        if settings.demo_profile_selection_enabled and settings.demo_scorecard_file
        else None
    )

    @app.middleware("http")
    async def require_demo_archive(request: Request, call_next):
        if request.headers.get("X-Memoria-Archive") != "required":
            return await call_next(request)
        if archive is None:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": "Configure MEMORIA_SIMULATION_FILE on the backend"},
            )
        response = await call_next(request)
        response.headers["X-Memoria-Archive"] = "active"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "X-Dev-User", "X-Organization"],
    )
    database = create_database(settings.database_url)
    app.state.database = database
    if providers is None:
        providers = create_database_providers(
            database.sessions, authored_policies=AuthoredPolicies.from_package()
        )
        progress_data = DatabaseAgentProgressDataAccess(
            database.sessions, agent_progress_queries, archive
        )
        if agent_progress is None:
            agent_progress = AgentProgressInteractor(progress_data)
        if manager_progress is None:
            manager_progress = ManagerProgressInteractor(progress_data)
    app.state.agent_progress = agent_progress
    app.state.manager_progress = manager_progress
    app.state.providers = (
        ArchivedReads(providers, archive).bind() if archive else providers
    )
    app.state.call_writes_disabled = archive is not None
    app.state.narration_cache = (
        archive.narration_directory if archive else DEFAULT_CACHE
    )
    app.state.settings = settings
    # The one place the configured demo IDs are read. Routes ask this object.
    app.state.demo_profiles = SeededDemoProfiles(
        app.state.providers.demo_profiles,
        demo_profile_ids() if settings.public_demo else frozenset(),
        any_profile=settings.dev_identity_enabled,
    )
    # Analysis always reads and writes PostgreSQL; tests inject their own adapter.
    if settings.layer2_pilot_enabled:
        from backend.frameworks.data_access.scoring_setup import (
            load_scoring_catalogue,
            pilot_services,
        )

        pilot_analysis, pilot_import = pilot_services(
            database.sessions, settings, load_scoring_catalogue()
        )
        analysis = analysis or pilot_analysis
        knowledge_import = knowledge_import or pilot_import
    app.state.analysis = analysis or AnalysisService(database.sessions)
    app.state.assessment_runs = AssessmentRunsInteractor(
        AnalysisRunsAdapter(app.state.analysis)
    )
    app.state.knowledge_import = knowledge_import or KnowledgeImportService(
        database.sessions
    )

    @app.exception_handler(ProviderUnavailableError)
    async def provider_unavailable(request: Request, exc: ProviderUnavailableError):
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Data source unavailable"},
        )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    async def readiness(
        session: Annotated[AsyncSession, Depends(get_db_session)],
    ):
        try:
            await session.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            # Probes call this often while the database is down; one line is
            # enough, a full traceback on every probe just floods the logs.
            logger.warning("Readiness check failed: %s", _first_line(exc))
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="database unavailable",
            ) from None
        return {"status": "ready"}

    app.include_router(demo.router)
    app.include_router(viewer.router)
    app.include_router(conversations.router)
    app.include_router(calls.router)
    app.include_router(narration.router)
    app.include_router(knowledge.router)
    app.include_router(analysis_api.router)
    app.include_router(reviews.router)
    app.include_router(progress.router)
    app.include_router(knowledge_review.router)
    return app


def _first_line(exc: SQLAlchemyError) -> str:
    cause = getattr(exc, "orig", None) or exc
    lines = str(cause).strip().splitlines()
    return f"{type(cause).__name__}: {lines[0] if lines else ''}"


app = create_app()
