"""Persistent, tenant-scoped preferences."""
from alembic import op
import sqlalchemy as sa
revision = '0007_agent_memory'
down_revision = '0006_whatsapp'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('agent_memories',
        sa.Column('id', sa.String(64), primary_key=True),
        sa.Column('client_id', sa.String(36), sa.ForeignKey('clients.id'), nullable=False),
        sa.Column('owner', sa.String(100), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('topic', sa.String(100), nullable=False),
        sa.Column('value', sa.String(240), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('observations', sa.Integer(), nullable=False),
        sa.Column('last_day', sa.String(10), nullable=False),
        sa.Column('source', sa.String(64), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False))
    op.create_index('ix_memory_owner', 'agent_memories', ['client_id', 'owner', 'status'])


def downgrade():
    op.drop_table('agent_memories')
