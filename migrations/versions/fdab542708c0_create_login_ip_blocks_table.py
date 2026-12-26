"""Create login IP blocks table

Revision ID: fdab542708c0
Revises: 28824dcda02a
Create Date: 2026-12-26 09:38:11.608607
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "fdab542708c0"
down_revision = "28824dcda02a"
branch_labels = None
depends_on = None


def upgrade():

    # Create IP blocking table.
    op.create_table(
        "login_ip_blocks",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("ip_address", sa.String(length=45), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), nullable=False),
        sa.Column(
            "blocked_until",
            sa.DateTime(timezone=True),
            nullable=True
        ),
        sa.Column(
            "permanently_blocked",
            sa.Boolean(),
            nullable=False
        ),
        sa.Column(
            "escalate_on_next_failure",
            sa.Boolean(),
            nullable=False
        ),
        sa.Column(
            "last_failed_at",
            sa.DateTime(timezone=True),
            nullable=True
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False
        ),
        sa.PrimaryKeyConstraint("id")
    )

    # Unique index for IP addresses.
    with op.batch_alter_table("login_ip_blocks") as batch_op:
        batch_op.create_index(
            "ix_login_ip_blocks_ip_address",
            ["ip_address"],
            unique=True
        )

    # Allow trusted devices to have no database expiration.
    with op.batch_alter_table("trusted_devices") as batch_op:
        batch_op.alter_column(
            "expires_at",
            existing_type=postgresql.TIMESTAMP(timezone=True),
            nullable=True
        )


def downgrade():

    # Restore a finite expiration for devices before
    # changing the column back to NOT NULL.
    op.execute("""
        UPDATE trusted_devices
        SET expires_at = CURRENT_TIMESTAMP
        WHERE expires_at IS NULL
    """)

    with op.batch_alter_table("trusted_devices") as batch_op:
        batch_op.alter_column(
            "expires_at",
            existing_type=postgresql.TIMESTAMP(timezone=True),
            nullable=False
        )

    # Remove IP blocking table.
    op.drop_table("login_ip_blocks")