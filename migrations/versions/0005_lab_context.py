"""Conversation context scoped to installation and administrator."""
from alembic import op
import sqlalchemy as sa
revision = '0005_lab_context'
down_revision = '0004_agent_lab'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('lab_runs', sa.Column('message', sa.Text(), nullable=True))
    op.create_index('ix_lab_context', 'lab_runs', ['client_id','admin_id','created_at'])

def downgrade():
    op.drop_index('ix_lab_context', table_name='lab_runs')
    op.drop_column('lab_runs','message')
