"""Record the initiator of a System approval separately from its actor."""

import sqlalchemy as sa

from alembic import op

revision = "57e98e6b41a2"
down_revision = "6bed2d3a75ca"
branch_labels = None
depends_on = None

TABLE = "knowledge_reviews"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("initiated_by_membership_id", sa.Integer()))
    op.create_foreign_key(
        "fk_knowledge_review_initiator",
        TABLE,
        "organization_memberships",
        ["organization_id", "initiated_by_membership_id"],
        ["organization_id", "id"],
    )
    op.create_index(
        "ix_knowledge_reviews_initiator",
        TABLE,
        ["organization_id", "initiated_by_membership_id"],
    )
    op.alter_column(TABLE, "reviewer_membership_id", nullable=True)
    op.create_check_constraint(
        "knowledge_review_actor",
        TABLE,
        "(reviewer_membership_id IS NOT NULL AND initiated_by_membership_id IS NULL) OR "
        "(reviewer_membership_id IS NULL AND initiated_by_membership_id IS NOT NULL AND action = 'approved')",
    )


def downgrade() -> None:
    if (
        op.get_bind()
        .execute(
            sa.text(
                f"SELECT EXISTS (SELECT 1 FROM {TABLE} WHERE reviewer_membership_id IS NULL)"
            )
        )
        .scalar_one()
    ):
        raise RuntimeError("System approvals cannot be represented in the old schema.")
    op.drop_constraint("knowledge_review_actor", TABLE, type_="check")
    op.alter_column(TABLE, "reviewer_membership_id", nullable=False)
    op.drop_constraint("fk_knowledge_review_initiator", TABLE, type_="foreignkey")
    op.drop_index("ix_knowledge_reviews_initiator", table_name=TABLE)
    op.drop_column(TABLE, "initiated_by_membership_id")
