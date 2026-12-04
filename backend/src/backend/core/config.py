from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.entities.knowledge_health import HealthLimits, conflict_threshold


class Settings(BaseSettings):
    """Application settings, read from the environment and the backend .env file."""

    database_url: str = "postgresql+psycopg://app:app@localhost:5432/callassist"
    # MIGRATION_DATABASE_URL. Migrations change tables, so in production they run
    # as the admin user while the app connects as a user that can only change data.
    migration_database_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "MIGRATION_DATABASE_URL", "migration_database_url"
        ),
    )

    # MEMORIA_APP_ENV. Defaults to production so development shortcuts are off
    # unless someone opts in.
    app_env: Literal["development", "test", "production"] = Field(
        default="production",
        validation_alias=AliasChoices("MEMORIA_APP_ENV", "app_env"),
    )
    cors_origins: str = Field(
        default="",
        validation_alias=AliasChoices("MEMORIA_CORS_ORIGINS", "cors_origins"),
    )
    public_demo: bool = Field(
        default=False,
        validation_alias=AliasChoices("MEMORIA_PUBLIC_DEMO", "public_demo"),
    )
    demo_scorecard_file: Path | None = Field(
        default=None, validation_alias="MEMORIA_SIMULATION_FILE"
    )

    demo_narration_directory: Path | None = Field(
        default=None, validation_alias="MEMORIA_SIMULATION_NARRATION_DIR"
    )

    layer2_template_pilot: bool = False
    layer2_luna_review: str | None = None
    layer2_luna_followup: str | None = None
    layer2_policy_assessments: str | None = None
    layer2_policy_questions: str | None = None

    knowledge_draft_threshold: int = Field(default=10, ge=1)
    knowledge_conflict_threshold_override: int | None = Field(default=None, ge=1)
    knowledge_recent_call_days: int = Field(default=30, ge=1)
    knowledge_stale_entry_days: int = Field(default=60, ge=1)

    @property
    def knowledge_conflict_threshold(self) -> int:
        return conflict_threshold(
            self.knowledge_draft_threshold, self.knowledge_conflict_threshold_override
        )

    @property
    def knowledge_health_limits(self) -> HealthLimits:
        return HealthLimits(
            recent_call_days=self.knowledge_recent_call_days,
            stale_entry_days=self.knowledge_stale_entry_days,
            conflict_threshold=self.knowledge_conflict_threshold,
        )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @property
    def migrations_url(self) -> str:
        """The database URL Alembic uses: the admin URL if set, else the app's."""
        return self.migration_database_url or self.database_url

    @property
    def dev_identity_enabled(self) -> bool:
        return self.app_env in ("development", "test")

    @property
    def demo_profile_selection_enabled(self) -> bool:
        return self.dev_identity_enabled or self.public_demo

    @property
    def layer2_pilot_enabled(self) -> bool:
        """The pilot runs locally and in the public demo, never in a real deployment."""
        return self.layer2_template_pilot and self.demo_profile_selection_enabled

    @property
    def allowed_cors_origins(self) -> list[str]:
        """Exact browser origins configured for the deployed frontend."""
        origins = [
            origin.strip().rstrip("/") for origin in self.cors_origins.split(",")
        ]
        for origin in filter(None, origins):
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError(
                    "MEMORIA_CORS_ORIGINS must contain exact HTTP(S) origins"
                )
        return list(dict.fromkeys(origin for origin in origins if origin))


@lru_cache
def get_settings() -> Settings:
    """Settings for entry points that have no app to ask: scripts and Alembic.

    The app itself is given its settings by ``create_app()``. Nothing is read
    when this module is imported, so importing it never fails on bad settings.
    """
    return Settings()
