"""Per-installation WhatsApp identity and permission policy."""
from alembic import op
import sqlalchemy as sa

revision = '0010_user_access'
down_revision = '0009_agent_personality'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('user_access',
        sa.Column('client_id', sa.String(36), sa.ForeignKey('clients.id'), primary_key=True),
        sa.Column('mode', sa.String(20), nullable=False),
        sa.Column('members', sa.JSON(), nullable=False),
        sa.Column('revision', sa.String(36), nullable=False))


def downgrade():
    op.drop_table('user_access')
