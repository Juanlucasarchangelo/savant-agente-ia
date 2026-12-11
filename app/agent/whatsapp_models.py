from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database.connection import Base


class WhatsAppConfig(Base):
    __tablename__ = 'whatsapp_configs'
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey('clients.id'), primary_key=True)
    base_url: Mapped[str] = mapped_column(String(500), nullable=False)
    instance: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    assistant: Mapped[str] = mapped_column(String(80), nullable=False)
    groups: Mapped[list] = mapped_column(JSON, nullable=False)
    encrypted_key: Mapped[str] = mapped_column(Text, nullable=False)
    encrypted_groq: Mapped[str | None] = mapped_column(Text, nullable=True)
    webhook_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    interaction_mode: Mapped[str] = mapped_column(String(20), nullable=False, default='direct', server_default='direct')
    revision: Mapped[str] = mapped_column(String(36), nullable=False)


class WhatsAppRun(Base):
    __tablename__ = 'whatsapp_runs'
    __table_args__ = (Index('ix_wa_context','client_id','group_jid','sender','created_at'),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    client_id: Mapped[str] = mapped_column(String(36), ForeignKey('clients.id'), nullable=False)
    group_jid: Mapped[str] = mapped_column(String(80), nullable=False)
    sender: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
