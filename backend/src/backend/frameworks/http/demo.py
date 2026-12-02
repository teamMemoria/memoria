from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from backend.core.config import Settings
from backend.frameworks.http.auth import get_settings
from backend.frameworks.http.dependencies import DemoProfilesDep
from backend.schemas import DemoProfile

router = APIRouter(prefix="/api/demo")


@router.get("/profiles", response_model=list[DemoProfile])
async def list_demo_profiles(
    settings: Annotated[Settings, Depends(get_settings)],
    demo_profiles: DemoProfilesDep,
) -> list[DemoProfile]:
    # Picking a profile is how the demo signs in, so the list needs no identity.
    # It only exists where X-Dev-User is accepted; elsewhere it is a 404.
    if not settings.demo_profile_selection_enabled or not demo_profiles.available:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return await demo_profiles.list_profiles()
