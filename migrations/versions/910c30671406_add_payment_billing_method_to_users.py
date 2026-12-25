"""Add payment billing method to users

Revision ID: 661706eab10a
Revises: a25ce9723816
"""

from alembic import op
import sqlalchemy as sa

revision = "661706eab10a"
down_revision = "a25ce9723816"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column(
            "payment_billing_method",
            sa.String(length=30),
            nullable=False,
            server_default="move_in_date"
        )
    )


def downgrade():
    op.drop_column("users", "payment_billing_method")