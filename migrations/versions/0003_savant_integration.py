"""Savant connection and catalog per installation."""
from alembic import op
import sqlalchemy as sa

revision = '0003_savant_integration'
down_revision = '0002_admin_access'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('savant_integrations',
        sa.Column('client_id', sa.String(36), nullable=False),
        sa.Column('base_url', sa.String(500), nullable=False),
        sa.Column('encrypted_token', sa.Text(), nullable=False),
        sa.Column('revision', sa.String(36), nullable=False),
        sa.Column('catalog', sa.JSON(), nullable=True),
        sa.Column('synced_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('client_id'),
        sa.ForeignKeyConstraint(['client_id'], ['clients.id'], ondelete='CASCADE'),
        mysql_charset='utf8mb4', mysql_collate='utf8mb4_unicode_ci')


def downgrade():
    op.drop_table('savant_integrations')
