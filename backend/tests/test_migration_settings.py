"""Which database URL migrations use. No database needed."""

from backend.core.config import Settings

APP_URL = "postgresql+psycopg://memoria_app:app-secret@db:5432/memoria"
ADMIN_URL = "postgresql+psycopg://postgres:admin-secret@db:5432/memoria"


def settings(**values) -> Settings:
    # _env_file=None keeps a developer's .env out of the test.
    return Settings(_env_file=None, database_url=APP_URL, **values)


def test_migrations_use_the_admin_url_when_it_is_set():
    assert settings(migration_database_url=ADMIN_URL).migrations_url == ADMIN_URL


def test_the_app_keeps_its_own_url_when_an_admin_url_is_set():
    assert settings(migration_database_url=ADMIN_URL).database_url == APP_URL


def test_migrations_fall_back_to_the_app_url():
    assert settings().migrations_url == APP_URL


def test_an_empty_admin_url_falls_back_to_the_app_url():
    assert settings(migration_database_url="").migrations_url == APP_URL


def test_the_admin_url_can_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("MIGRATION_DATABASE_URL", ADMIN_URL)
    assert Settings(_env_file=None, database_url=APP_URL).migrations_url == ADMIN_URL
