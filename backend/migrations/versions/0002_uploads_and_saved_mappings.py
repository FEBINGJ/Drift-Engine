"""upload history and saved column mappings (Phase 6b)

Like 0001 this file does not import the app code.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-29 12:30:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')


def upgrade() -> None:
    op.create_table('org_mappings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('org_pk', sa.Integer(), nullable=False),
    sa.Column('column_map', _JSON, nullable=False),
    sa.Column('event_type_map', _JSON, nullable=False),
    sa.Column('outcome_map', _JSON, nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=True),
    sa.Column('date_format', sa.String(length=60), nullable=True),
    sa.Column('updated_by', sa.Integer(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['org_pk'], ['organisations.id'], ),
    sa.ForeignKeyConstraint(['updated_by'], ['admins.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_pk')
    )
    op.create_table('uploads',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('org_pk', sa.Integer(), nullable=False),
    sa.Column('admin_id', sa.Integer(), nullable=True),
    sa.Column('source', sa.String(length=10), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('filename', sa.String(length=120), nullable=False),
    sa.Column('bytes', sa.BigInteger(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('rows_read', sa.Integer(), nullable=False),
    sa.Column('accepted', sa.Integer(), nullable=False),
    sa.Column('duplicates', sa.Integer(), nullable=False),
    sa.Column('rejected', sa.Integer(), nullable=False),
    sa.Column('note', sa.String(length=1000), nullable=True),
    sa.Column('summary', _JSON, nullable=False),
    sa.Column('rejections', _JSON, nullable=False),
    sa.Column('scoring_status', sa.String(length=10), nullable=False),
    sa.Column('score_run_id', sa.Integer(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['admin_id'], ['admins.id'], ),
    sa.ForeignKeyConstraint(['org_pk'], ['organisations.id'], ),
    sa.ForeignKeyConstraint(['score_run_id'], ['score_runs.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('uploads', schema=None) as batch_op:
        batch_op.create_index('ix_uploads_org_id', ['org_pk', 'id'], unique=False)
        batch_op.create_index('ix_uploads_org_hash', ['org_pk', 'sha256'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('uploads', schema=None) as batch_op:
        batch_op.drop_index('ix_uploads_org_hash')
        batch_op.drop_index('ix_uploads_org_id')
    op.drop_table('uploads')
    op.drop_table('org_mappings')
