"""Add login activity tracking

Revision ID: 28824dcda02a
Revises: 4e58ae19cd2c
Create Date: 2026-12-25 00:51:44.790290
"""

from alembic import op
import sqlalchemy as sa


revision = '28824dcda02a'
down_revision = '4e58ae19cd2c'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'login_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('username', sa.String(length=80), nullable=True),
        sa.Column('full_name', sa.String(length=150), nullable=True),
        sa.Column('role', sa.String(length=20), nullable=True),
        sa.Column('ip_address', sa.String(length=45), nullable=True),
        sa.Column('device_type', sa.String(length=50), nullable=True),
        sa.Column('device_name', sa.String(length=150), nullable=True),
        sa.Column('browser', sa.String(length=100), nullable=True),
        sa.Column('operating_system', sa.String(length=100), nullable=True),
        sa.Column('user_agent', sa.Text(), nullable=True),
        sa.Column('login_status', sa.String(length=20), nullable=False),
        sa.Column('login_method', sa.String(length=30), nullable=False),
        sa.Column('failure_reason', sa.String(length=255), nullable=True),
        sa.Column('login_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ['user_id'],
            ['users.user_id'],
            ondelete='SET NULL'
        ),
        sa.PrimaryKeyConstraint('id')
    )

    op.create_index(
        'ix_login_history_ip_address',
        'login_history',
        ['ip_address']
    )
    op.create_index(
        'ix_login_history_login_at',
        'login_history',
        ['login_at']
    )
    op.create_index(
        'ix_login_history_login_status',
        'login_history',
        ['login_status']
    )
    op.create_index(
        'ix_login_history_user_id',
        'login_history',
        ['user_id']
    )
    op.create_index(
        'ix_login_history_username',
        'login_history',
        ['username']
    )


def downgrade():
    op.drop_index('ix_login_history_username', table_name='login_history')
    op.drop_index('ix_login_history_user_id', table_name='login_history')
    op.drop_index('ix_login_history_login_status', table_name='login_history')
    op.drop_index('ix_login_history_login_at', table_name='login_history')
    op.drop_index('ix_login_history_ip_address', table_name='login_history')

    op.drop_table('login_history')