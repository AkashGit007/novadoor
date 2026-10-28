"""visitors

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-21 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('visitors',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('visit_uid', sa.Uuid(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=True),
    sa.Column('purpose', sa.String(length=500), nullable=True),
    sa.Column('purpose_kind', sa.String(length=32), nullable=True),
    sa.Column('host', sa.String(length=200), nullable=True),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('event_uid', sa.String(length=64), server_default='', nullable=False),
    sa.Column('camera_id', sa.String(length=64), server_default='', nullable=False),
    sa.Column('attended', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('attended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('attended_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['attended_by_id'], ['users.id'], name=op.f('fk_visitors_attended_by_id_users'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_visitors')),
    sa.UniqueConstraint('visit_uid', name=op.f('uq_visitors_visit_uid'))
    )
    op.create_index(op.f('ix_visitors_occurred_at'), 'visitors', ['occurred_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_visitors_occurred_at'), table_name='visitors')
    op.drop_table('visitors')
