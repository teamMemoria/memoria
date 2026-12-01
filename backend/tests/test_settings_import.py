"""Importing the config module must not read the environment."""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def run_python(code: str, **environment: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        cwd=BACKEND,
        env={**os.environ, "PYTHONPATH": str(BACKEND / "src"), **environment},
        capture_output=True,
        text=True,
    )


def test_importing_config_does_not_build_settings():
    # An invalid value fails only when someone actually builds Settings.
    imported = run_python(
        "import backend.core.config as c; assert not hasattr(c, 'settings')",
        MEMORIA_APP_ENV="not-an-environment",
    )
    assert imported.returncode == 0, imported.stderr
    built = run_python(
        "from backend.core.config import get_settings; get_settings()",
        MEMORIA_APP_ENV="not-an-environment",
    )
    assert built.returncode != 0
    assert "app_env" in built.stderr or "MEMORIA_APP_ENV" in built.stderr


async def test_the_policy_seed_script_uses_the_shared_script_session(monkeypatch):
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, MagicMock

    from backend.data import seed_policies

    session = MagicMock()
    session.begin.return_value = AsyncMock()
    opened = []

    @asynccontextmanager
    async def fake_script_session():
        opened.append(True)
        yield session

    seed = AsyncMock(return_value=3)
    monkeypatch.setattr(seed_policies, "script_session", fake_script_session)
    monkeypatch.setattr(seed_policies, "seed_demo_policies", seed)

    await seed_policies.run("default")

    assert opened == [True]
    seed.assert_awaited_once_with(session, "default")
