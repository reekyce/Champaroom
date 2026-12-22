
"""create telegram utility sessions

Revision ID: 4e58ae19cd2c
Revises: bc78da73030b
"""

from alembic import op
import sqlalchemy as sa


revision = "4e58ae19cd2c"
down_revision = "bc78da73030b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "telegram_utility_sessions",

        sa.Column(
            "session_id",
            sa.Integer(),
            primary_key=True
        ),

        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.user_id", ondelete="CASCADE"),
            nullable=False
        ),

        sa.Column(
            "telegram_connection_id",
            sa.Integer(),
            sa.ForeignKey(
                "telegram_connections.telegram_connection_id",
                ondelete="CASCADE"
            ),
            nullable=False
        ),

        sa.Column(
            "chat_id",
            sa.BigInteger(),
            nullable=False
        ),

        sa.Column(
            "booking_id",
            sa.Integer(),
            sa.ForeignKey(
                "bookings.booking_id",
                ondelete="RESTRICT"
            ),
            nullable=False
        ),

        sa.Column(
            "room_id",
            sa.Integer(),
            sa.ForeignKey(
                "rooms.room_id",
                ondelete="RESTRICT"
            ),
            nullable=False
        ),

        sa.Column("reading_date", sa.Date(), nullable=False),

        sa.Column(
            "water_reading",
            sa.Numeric(12, 3),
            nullable=True
        ),

        sa.Column(
            "electricity_reading",
            sa.Numeric(12, 3),
            nullable=True
        ),

        sa.Column(
            "status",
            sa.String(length=30),
            nullable=False
        ),

        sa.Column(
            "reminder_message_id",
            sa.Integer(),
            nullable=True
        ),

        sa.Column(
            "form_message_id",
            sa.Integer(),
            nullable=True
        ),

        sa.Column(
            "completed_reading_id",
            sa.Integer(),
            sa.ForeignKey(
                "meter_readings.reading_id",
                ondelete="SET NULL"
            ),
            nullable=True
        ),

        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False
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
        )
    )

    op.create_index(
        "ix_telegram_utility_sessions_user_id",
        "telegram_utility_sessions",
        ["user_id"]
    )

    op.create_index(
        "ix_telegram_utility_sessions_telegram_connection_id",
        "telegram_utility_sessions",
        ["telegram_connection_id"]
    )

    op.create_index(
        "ix_telegram_utility_sessions_booking_id",
        "telegram_utility_sessions",
        ["booking_id"]
    )

    op.create_index(
        "ix_telegram_utility_sessions_room_id",
        "telegram_utility_sessions",
        ["room_id"]
    )

    op.create_index(
        "ix_telegram_utility_sessions_status",
        "telegram_utility_sessions",
        ["status"]
    )

    op.create_index(
        "ix_telegram_utility_sessions_expires_at",
        "telegram_utility_sessions",
        ["expires_at"]
    )


def downgrade():
    op.drop_table("telegram_utility_sessions")
