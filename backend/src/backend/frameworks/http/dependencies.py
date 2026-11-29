from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.interface_adapters.ports import Providers


def get_providers(request: Request) -> Providers:
    """The providers the app was started with. Tests override this to inject their own."""
    return request.app.state.providers


ProvidersDep = Annotated[Providers, Depends(get_providers)]


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """A session from the database this app was created with, closed after the request."""
    async with request.app.state.database.sessions() as session:
        yield session
