from alembic import context

from app.database.connection import Base, database_url, engine
from app.clients.models import Client  # Registers the model in Base.metadata.
from app.accounts.models import AdminUser, AdminSession  # Register account models.
from app.savant.models import SavantIntegration  # Register integration model.


from app.agent.models import AISettings, LabRun
from app.agent.whatsapp_models import WhatsAppConfig, WhatsAppRun

from app.memory.models import Memory
from app.knowledge.models import KnowledgeArticle

from app.agent.personality import AgentPersonality

from app.users.access import UserAccess

target_metadata = Base.metadata


def run_migrations_offline():
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
