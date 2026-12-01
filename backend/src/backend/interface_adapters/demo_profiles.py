"""Demo sign-in in one place: who can be picked, and who may sign in."""

from backend.interface_adapters.ports import DemoProfileProvider
from backend.schemas import DemoProfile


class SeededDemoProfiles:
    """The profiles a provider lists, limited to the seeded ones where it matters.

    Development and test accept any profile. The public demo accepts only the
    configured seed IDs, whichever provider lists the profiles. ``create_app()``
    builds this once, so routes never read the profiles file themselves.
    """

    def __init__(
        self,
        profiles: DemoProfileProvider | None,
        seeded_ids: frozenset[str],
        *,
        any_profile: bool,
    ):
        self._profiles = profiles
        self._seeded_ids = seeded_ids
        self._any_profile = any_profile

    @property
    def available(self) -> bool:
        return self._profiles is not None

    async def list_profiles(self) -> list[DemoProfile]:
        if self._profiles is None:
            return []
        profiles = await self._profiles.list_profiles()
        return [profile for profile in profiles if self.can_sign_in(profile.id)]

    def can_sign_in(self, profile_id: str) -> bool:
        return self._any_profile or profile_id in self._seeded_ids
