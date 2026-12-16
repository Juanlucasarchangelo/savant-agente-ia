"""Separate intentional suspension from legacy registration status."""
from alembic import op
import sqlalchemy as sa
revision = '0012_client_control'
down_revision = '0011_wa_interaction'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('clients', sa.Column('administratively_disabled', sa.Boolean(), nullable=False, server_default=sa.false()))

def downgrade():
    op.drop_column('clients', 'administratively_disabled')
