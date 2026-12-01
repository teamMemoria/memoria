"""Track answers an import replaced, and let the System record the rejection."""

import sqlalchemy as sa

from alembic import op

revision = "cb8476d65875"
down_revision = "57e98e6b41a2"
branch_labels = None
depends_on = None

REVIEWS = "knowledge_reviews"
ACTOR = "knowledge_review_actor"
MANAGER_ONLY = (
    "(reviewer_membership_id IS NOT NULL AND initiated_by_membership_id IS NULL) OR "
    "(reviewer_membership_id IS NULL AND initiated_by_membership_id IS NOT NULL "
    "AND action = 'approved')"
)


def upgrade() -> None:
    op.create_table(
        "knowledge_updates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.Integer(), nullable=False),
        sa.Column("draft_id", sa.Integer(), nullable=False),
        sa.Column("replaced_draft_id", sa.Integer(), nullable=False),
        sa.Column("calls_changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("support", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "kept",
                "reverted",
                name="knowledge_update_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="open",
            nullable=False,
        ),
        sa.Column("reviewer_membership_id", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'open') = (reviewed_at IS NULL)",
            name="ck_knowledge_update_review",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "draft_id"],
            ["knowledge_drafts.organization_id", "knowledge_drafts.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "replaced_draft_id"],
            ["knowledge_drafts.organization_id", "knowledge_drafts.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "reviewer_membership_id"],
            ["organization_memberships.organization_id", "organization_memberships.id"],
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"], ["organizations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    for name, column in [
        ("ix_knowledge_updates_draft", "draft_id"),
        ("ix_knowledge_updates_replaced_draft", "replaced_draft_id"),
        ("ix_knowledge_updates_reviewer", "reviewer_membership_id"),
    ]:
        op.create_index(name, "knowledge_updates", ["organization_id", column])
    # An import that replaces an answer rejects the old draft as the System.
    op.drop_constraint(ACTOR, REVIEWS, type_="check")
    op.create_check_constraint(
        ACTOR, REVIEWS, MANAGER_ONLY.replace("= 'approved'", "IN ('approved', 'rejected')")
    )


def downgrade() -> None:
    if (
        op.get_bind()
        .execute(
            sa.text(
                f"SELECT EXISTS (SELECT 1 FROM {REVIEWS} "
                "WHERE reviewer_membership_id IS NULL AND action = 'rejected')"
            )
        )
        .scalar_one()
    ):
        raise RuntimeError("System rejections cannot be represented in the old schema.")
    op.drop_constraint(ACTOR, REVIEWS, type_="check")
    op.create_check_constraint(ACTOR, REVIEWS, MANAGER_ONLY)
    op.drop_table("knowledge_updates")
