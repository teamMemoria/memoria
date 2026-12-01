"""Demo sign-in rules, without an app or a database."""

from backend.interface_adapters.demo_profiles import SeededDemoProfiles
from backend.schemas import DemoProfile

SEEDED = frozenset({"demo-agent-01", "demo-manager-01"})


class Listed:
    async def list_profiles(self):
        return [
            DemoProfile(id="demo-agent-01", display_name="Alex", role="agent"),
            DemoProfile(id="demo-unlisted", display_name="Other", role="agent"),
            DemoProfile(id="demo-manager-01", display_name="Manager", role="manager"),
        ]


def test_the_public_demo_only_accepts_seeded_profiles():
    profiles = SeededDemoProfiles(Listed(), SEEDED, any_profile=False)
    assert profiles.can_sign_in("demo-agent-01")
    assert not profiles.can_sign_in("demo-unlisted")
    assert not profiles.can_sign_in("agent-alex-morgan")


async def test_the_public_demo_only_lists_seeded_profiles():
    profiles = SeededDemoProfiles(Listed(), SEEDED, any_profile=False)
    assert [p.id for p in await profiles.list_profiles()] == [
        "demo-agent-01",
        "demo-manager-01",
    ]


async def test_development_accepts_and_lists_any_profile():
    profiles = SeededDemoProfiles(Listed(), frozenset(), any_profile=True)
    assert profiles.can_sign_in("agent-alex-morgan")
    assert len(await profiles.list_profiles()) == 3


async def test_without_a_provider_there_is_nothing_to_pick():
    profiles = SeededDemoProfiles(None, SEEDED, any_profile=False)
    assert not profiles.available
    assert await profiles.list_profiles() == []
