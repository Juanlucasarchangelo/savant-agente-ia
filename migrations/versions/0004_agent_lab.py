"""Shared AI configuration and idempotent laboratory runs."""
from alembic import op
import sqlalchemy as sa
revision = '0004_agent_lab'
down_revision = '0003_savant_integration'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('ai_settings', sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('model', sa.String(100), nullable=False), sa.Column('effort', sa.String(16), nullable=False),
        sa.Column('encrypted_key', sa.Text(), nullable=False))
    op.create_table('lab_runs', sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('client_id', sa.String(36), sa.ForeignKey('clients.id'), nullable=False),
        sa.Column('admin_id', sa.Integer(), nullable=False), sa.Column('status', sa.String(24), nullable=False),
        sa.Column('result', sa.JSON(), nullable=True), sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False))
    op.create_index('ix_lab_runs_client_id', 'lab_runs', ['client_id'])


def downgrade():
    op.drop_index('ix_lab_runs_client_id', table_name='lab_runs')
    op.drop_table('lab_runs')
    op.drop_table('ai_settings')
