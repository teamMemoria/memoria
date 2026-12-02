from collections.abc import AsyncIterator
from pathlib import Path
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.errors import ProviderUnavailableError
from backend.interface_adapters.demo_profiles import SeededDemoProfiles
from backend.interface_adapters.ports import Providers
from backend.use_cases.progress import AgentProgressInputBoundary


def get_providers(request: Request) -> Providers:
    """The providers the app was started with. Tests override this to inject their own."""
    return request.app.state.providers


ProvidersDep = Annotated[Providers, Depends(get_providers)]


def get_demo_profiles(request: Request) -> SeededDemoProfiles:
    """Who can be picked on the entry screen, and who may sign in as a demo user."""
    return request.app.state.demo_profiles


DemoProfilesDep = Annotated[SeededDemoProfiles, Depends(get_demo_profiles)]


def get_agent_progress(request: Request) -> AgentProgressInputBoundary:
    """The daily progress use case, built once at startup. It needs the database."""
    agent_progress = request.app.state.agent_progress
    if agent_progress is None:
        raise ProviderUnavailableError("no agent progress data access configured")
    return agent_progress


AgentProgressDep = Annotated[AgentProgressInputBoundary, Depends(get_agent_progress)]


def narration_cache(request: Request) -> Path:
    return request.app.state.narration_cache


def require_saved_calls(request: Request) -> None:
    if request.app.state.call_writes_disabled:
        raise HTTPException(405, "Simulation scorecards are read-only")


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session from the database this app was created with, closed after the request."""
    async with request.app.state.database.sessions() as session:
        yield session
