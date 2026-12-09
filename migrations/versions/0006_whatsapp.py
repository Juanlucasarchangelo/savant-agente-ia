"""Per-installation WhatsApp configuration and idempotent message records."""
from alembic import op
import sqlalchemy as sa
revision='0006_whatsapp'
down_revision='0005_lab_context'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('whatsapp_configs',sa.Column('client_id',sa.String(36),sa.ForeignKey('clients.id'),primary_key=True),sa.Column('base_url',sa.String(500),nullable=False),sa.Column('instance',sa.String(120),nullable=False,unique=True),sa.Column('assistant',sa.String(80),nullable=False),sa.Column('groups',sa.JSON(),nullable=False),sa.Column('encrypted_key',sa.Text(),nullable=False),sa.Column('encrypted_groq',sa.Text(),nullable=True),sa.Column('webhook_hash',sa.String(64),nullable=False),sa.Column('enabled',sa.Boolean(),nullable=False),sa.Column('revision',sa.String(36),nullable=False))
    op.create_table('whatsapp_runs',sa.Column('id',sa.String(64),primary_key=True),sa.Column('client_id',sa.String(36),sa.ForeignKey('clients.id'),nullable=False),sa.Column('group_jid',sa.String(80),nullable=False),sa.Column('sender',sa.String(80),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False),sa.Column('status',sa.String(24),nullable=False),sa.Column('message',sa.Text(),nullable=True),sa.Column('result',sa.JSON(),nullable=True))
    op.create_index('ix_wa_context','whatsapp_runs',['client_id','group_jid','sender','created_at'])

def downgrade():
    op.drop_table('whatsapp_runs')
    op.drop_table('whatsapp_configs')
