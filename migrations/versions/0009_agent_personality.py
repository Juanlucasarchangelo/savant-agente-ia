"""Per-installation conversation style."""
from alembic import op
import sqlalchemy as sa

revision = '0009_agent_personality'
down_revision = '0008_technical_knowledge'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('agent_personalities',
        sa.Column('client_id', sa.String(36), sa.ForeignKey('clients.id'), primary_key=True),
        sa.Column('tone', sa.String(20), nullable=False),
        sa.Column('length', sa.String(20), nullable=False))


def downgrade():
    op.drop_table('agent_personalities')
