
"""Add gender to users

Revision ID: 17c27fa8f14d
Revises: a1290ab28c6e
Create Date: 2026-12-13 23:22:47.578533

"""

from alembic import op
import sqlalchemy as sa


# Revision identifiers
revision = '17c27fa8f14d'
down_revision = 'a1290ab28c6e'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'users',
        sa.Column(
            'gender',
            sa.String(length=20),
            nullable=True
        )
    )


def downgrade():
    op.drop_column('users', 'gender')
