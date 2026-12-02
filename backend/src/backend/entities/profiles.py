"""How demo profiles are told apart and named. Plain rules, no files or database."""

# Every demo profile ID starts with this, so demo users are easy to tell apart
# from real ones.
DEMO_PREFIX = "demo-"


def profile_display_name(external_id: str, name: str) -> str:
    """Keep legacy demo metadata out of names, without changing identity IDs."""
    if not external_id.startswith(DEMO_PREFIX):
        return name
    name = name.removesuffix(" (demo)")
    return "Manager" if name == "Demo Manager" else name
