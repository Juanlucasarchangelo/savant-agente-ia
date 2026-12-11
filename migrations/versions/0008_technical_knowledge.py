"""Curated shared technical knowledge."""
from alembic import op
import sqlalchemy as sa

revision='0008_technical_knowledge'
down_revision='0007_agent_memory'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('knowledge_articles',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('title',sa.String(160),nullable=False),
        sa.Column('category',sa.String(80),nullable=False),
        sa.Column('source',sa.String(240),nullable=False),
        sa.Column('content',sa.Text(),nullable=False),
        sa.Column('search_text',sa.Text(),nullable=False),
        sa.Column('enabled',sa.Boolean(),nullable=False),
        sa.Column('updated_at',sa.DateTime(),nullable=False))
    op.create_index('ix_knowledge_articles_enabled','knowledge_articles',['enabled'])


def downgrade():
    op.drop_table('knowledge_articles')
