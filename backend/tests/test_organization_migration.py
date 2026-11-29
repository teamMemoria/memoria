import os
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from sqlalchemy import make_url

from backend.core.config import get_settings
from tests.conftest import ADMIN_URL as SCRATCH_ADMIN_URL
from tests.conftest import TEST_DATABASE_URL, _same_database

ADMIN_URL = os.getenv("TEST_ADMIN_URL", SCRATCH_ADMIN_URL)
MIGRATION_DB = os.getenv("TEST_MIGRATION_DB", "callassist_organization_migration_test")
MIGRATION_URL = (
    make_url(ADMIN_URL).set(database=MIGRATION_DB).render_as_string(hide_password=False)
)
ALEMBIC_URL = MIGRATION_URL.replace("postgresql://", "postgresql+psycopg://", 1)
SOURCE_DIR = Path(__file__).resolve().parents[1] / "src"


def alembic_env() -> dict[str, str]:
    return {
        **os.environ,
        "DATABASE_URL": ALEMBIC_URL,
        "MIGRATION_DATABASE_URL": ALEMBIC_URL,
        "PYTHONPATH": str(SOURCE_DIR),
    }


def run_alembic(revision: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", revision],
        env=alembic_env(),
        cwd=SOURCE_DIR.parent,
        check=True,
        capture_output=True,
    )


def test_populated_database_is_backfilled_without_losing_reviewer_names():
    assert not _same_database(MIGRATION_URL, get_settings().database_url)
    assert not _same_database(MIGRATION_URL, TEST_DATABASE_URL)
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(MIGRATION_DB)
            )
        )
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(MIGRATION_DB)))

    try:
        with psycopg.connect(MIGRATION_URL, autocommit=True) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        run_alembic("4024e756007c")

        with psycopg.connect(MIGRATION_URL, autocommit=True) as conn:
            agent_id = conn.execute(
                "INSERT INTO agents (external_id) VALUES ('legacy-agent') RETURNING id"
            ).fetchone()[0]
            topic_id = conn.execute(
                """
                INSERT INTO topics (source_dataset, name)
                VALUES ('HarperValleyBank', 'Card replacement')
                RETURNING id
                """
            ).fetchone()[0]
            conversation_id = conn.execute(
                """
                INSERT INTO conversations (
                    source_dataset, original_id, channel, agent_id, topic_id,
                    curated_id
                )
                VALUES (
                    'HarperValleyBank', 'legacy-call', 'voice', %s, %s,
                    'HVB-LEGACY'
                )
                RETURNING id
                """,
                (agent_id, topic_id),
            ).fetchone()[0]
            draft_id = conn.execute(
                """
                INSERT INTO knowledge_drafts (topic_id, answer_text, status)
                VALUES (%s, 'Legacy answer', 'pending')
                RETURNING id
                """,
                (topic_id,),
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO knowledge_draft_conversations (draft_id, conversation_id)
                VALUES (%s, %s)
                """,
                (draft_id, conversation_id),
            )
            review_id = conn.execute(
                """
                INSERT INTO knowledge_reviews (draft_id, action, reviewer)
                VALUES (%s, 'approved', 'Legacy Manager')
                RETURNING id
                """,
                (draft_id,),
            ).fetchone()[0]
            entry_id = conn.execute(
                """
                INSERT INTO knowledge_entries (
                    topic_id, answer_text, status, approved_review_id
                )
                VALUES (%s, 'Legacy answer', 'approved', %s)
                RETURNING id
                """,
                (topic_id, review_id),
            ).fetchone()[0]
            audit_id = conn.execute(
                "INSERT INTO audits (conversation_id) VALUES (%s) RETURNING id",
                (conversation_id,),
            ).fetchone()[0]
            finding_id = conn.execute(
                """
                INSERT INTO findings (
                    audit_id, category, result, feedback, knowledge_entry_id
                )
                VALUES (%s, 'answer_support', 'pass', 'Supported', %s)
                RETURNING id
                """,
                (audit_id, entry_id),
            ).fetchone()[0]

        run_alembic("c75d2d9e41af")
        with psycopg.connect(MIGRATION_URL, autocommit=True) as conn:
            flag_id = conn.execute(
                """
                INSERT INTO feedback_flags (finding_id, agent_id, reason)
                VALUES (%s, %s, 'Please review') RETURNING id
                """,
                (finding_id, agent_id),
            ).fetchone()[0]
            conn.execute(
                """
                INSERT INTO manager_reviews (
                    feedback_flag_id, outcome, reviewer, reason, feedback
                ) VALUES (%s, 'confirmed', 'Legacy Feedback Manager', 'Reviewed', 'Confirmed')
                """,
                (flag_id,),
            )

        run_alembic("head")

        with psycopg.connect(MIGRATION_URL) as conn:
            assert conn.execute(
                """
                SELECT f.name, v.version_number, count(c.id)
                FROM audits AS a
                JOIN evaluation_form_versions AS v ON v.id = a.evaluation_form_version_id
                JOIN evaluation_forms AS f ON f.id = v.form_id
                JOIN evaluation_criteria AS c ON c.form_version_id = v.id
                WHERE a.id = %s
                GROUP BY f.name, v.version_number
                """,
                (audit_id,),
            ).fetchall() == [("Default quality form", 1, 4)]
            default_org_id = conn.execute(
                "SELECT id FROM organizations WHERE slug = 'default'"
            ).fetchone()[0]
            for table in (
                "agents",
                "topics",
                "conversations",
                "knowledge_drafts",
                "knowledge_draft_conversations",
                "knowledge_reviews",
                "knowledge_entries",
                "audits",
                "findings",
                "feedback_flags",
                "manager_reviews",
            ):
                assert conn.execute(
                    f"SELECT DISTINCT organization_id FROM {table}"
                ).fetchall() == [(default_org_id,)]

            assert conn.execute(
                """
                SELECT u.display_name, om.role
                FROM knowledge_reviews AS kr
                JOIN organization_memberships AS om
                  ON om.id = kr.reviewer_membership_id
                JOIN users AS u ON u.id = om.user_id
                """
            ).fetchall() == [("Legacy Manager", "manager")]
            assert conn.execute(
                """
                SELECT u.display_name, om.role
                FROM manager_reviews AS mr
                JOIN organization_memberships AS om ON om.id = mr.reviewer_membership_id
                JOIN users AS u ON u.id = om.user_id
                """
            ).fetchall() == [("Legacy Feedback Manager", "manager")]

        subprocess.run(
            [sys.executable, "-m", "alembic", "downgrade", "c75d2d9e41af"],
            env=alembic_env(),
            cwd=SOURCE_DIR.parent,
            check=True,
            capture_output=True,
        )
        with psycopg.connect(MIGRATION_URL) as conn:
            assert conn.execute(
                "SELECT reviewer FROM knowledge_reviews"
            ).fetchall() == [("Legacy Manager",)]
            assert conn.execute("SELECT reviewer FROM manager_reviews").fetchall() == [
                ("Legacy Feedback Manager",)
            ]
        run_alembic("head")
    finally:
        with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(MIGRATION_DB)
                )
            )
