
"""Add missing booking move in fields

Revision ID: a2ec48d7db23
Revises: 661706eab10a
Create Date: 2026-12-12 13:12:38.811044
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = 'a2ec48d7db23'
down_revision = '661706eab10a'
branch_labels = None
depends_on = None


def upgrade():
    inspector = inspect(op.get_bind())
    existing_columns = {
        column['name']
        for column in inspector.get_columns('bookings')
    }

    if 'actual_move_in_date' not in existing_columns:
        op.add_column(
            'bookings',
            sa.Column(
                'actual_move_in_date',
                sa.Date(),
                nullable=True
            )
        )

    if 'is_move_in_completed' not in existing_columns:
        op.add_column(
            'bookings',
            sa.Column(
                'is_move_in_completed',
                sa.Boolean(),
                nullable=False,
                server_default=sa.false()
            )
        )


def downgrade():
    inspector = inspect(op.get_bind())
    existing_columns = {
        column['name']
        for column in inspector.get_columns('bookings')
    }

    if 'is_move_in_completed' in existing_columns:
        op.drop_column('bookings', 'is_move_in_completed')

    if 'actual_move_in_date' in existing_columns:
        op.drop_column('bookings', 'actual_move_in_date')
