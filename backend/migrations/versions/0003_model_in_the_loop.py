"""the learned model of each organisation (Phase 6c)

Like 0001 and 0002 this file does not import the app code.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-30 10:00:00
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None

_JSON = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')


def upgrade() -> None:
    op.create_table('org_models',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('org_pk', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=10), nullable=False),
    sa.Column('trigger', sa.String(length=10), nullable=False),
    sa.Column('profile', sa.String(length=20), nullable=False),
    sa.Column('signature', sa.String(length=16), nullable=True),
    sa.Column('init', sa.String(length=10), nullable=False),
    sa.Column('n_inputs', sa.Integer(), nullable=False),
    sa.Column('train_days', sa.Integer(), nullable=False),
    sa.Column('val_days', sa.Integer(), nullable=False),
    sa.Column('users', sa.Integer(), nullable=False),
    sa.Column('first_date', sa.Date(), nullable=True),
    sa.Column('last_date', sa.Date(), nullable=True),
    sa.Column('val_error', sa.Float(), nullable=True),
    sa.Column('epochs_run', sa.Integer(), nullable=True),
    sa.Column('note', sa.String(length=1000), nullable=True),
    sa.Column('stats', _JSON, nullable=False),
    sa.Column('weights', sa.LargeBinary(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['org_pk'], ['organisations.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('org_pk', 'version', name='uq_model_version')
    )
    op.create_index('ix_models_org_id', 'org_models', ['org_pk', 'id'], unique=False)
    op.add_column('organisations', sa.Column('model_enabled', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('organisations', sa.Column('model_weight', sa.Float(), nullable=False, server_default='0.7'))
    op.add_column('daily_scores', sa.Column('drift_risk', sa.Float(), nullable=True))
    op.add_column('daily_scores', sa.Column('model_risk', sa.Float(), nullable=True))
    op.add_column('alerts', sa.Column('drift_risk', sa.Float(), nullable=True))
    op.add_column('alerts', sa.Column('model_risk', sa.Float(), nullable=True))
    op.add_column('score_runs', sa.Column('model_version', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('score_runs') as b:
        b.drop_column('model_version')
    with op.batch_alter_table('alerts') as b:
        b.drop_column('model_risk')
        b.drop_column('drift_risk')
    with op.batch_alter_table('daily_scores') as b:
        b.drop_column('model_risk')
        b.drop_column('drift_risk')
    with op.batch_alter_table('organisations') as b:
        b.drop_column('model_weight')
        b.drop_column('model_enabled')
    op.drop_index('ix_models_org_id', table_name='org_models')
    op.drop_table('org_models')
