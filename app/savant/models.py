from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database.connection import Base


class SavantIntegration(Base):
    __tablename__ = 'savant_integrations'
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey('clients.id', ondelete='CASCADE'), primary_key=True)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    encrypted_token: Mapped[str] = mapped_column(Text, nullable=False)
    revision: Mapped[str] = mapped_column(String(36), nullable=False)
    catalog: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
