from alembic import op
import sqlalchemy as sa
revision = '0011_wa_interaction'
down_revision = '0010_user_access'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('whatsapp_configs', sa.Column('interaction_mode', sa.String(20), nullable=False, server_default='direct'))

def downgrade():
    op.drop_column('whatsapp_configs', 'interaction_mode')
