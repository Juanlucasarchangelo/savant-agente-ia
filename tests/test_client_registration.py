from uuid import UUID

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.clients.models import Client
from app.clients.register import register_client
from app.database.connection import Base


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=[Client.__table__])
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


def test_register_new_client(session):
    client, created = register_client(session, slug="importsbr", name="ImportsBR", timezone="America/Sao_Paulo")
    session.commit()
    assert created
    assert UUID(client.id).version == 4
    assert client.is_active is False
    assert client.timezone == "America/Sao_Paulo"


def test_repeat_preserves_identity(session):
    first, _ = register_client(session, slug="importsbr", name="ImportsBR", timezone="America/Sao_Paulo")
    second, created = register_client(session, slug="IMPORTSBR", name="ImportsBR", timezone="America/Sao_Paulo")
    assert not created
    assert first.id == second.id
    assert session.scalar(select(func.count()).select_from(Client)) == 1


def test_conflicting_registration_does_not_overwrite(session):
    client, _ = register_client(session, slug="importsbr", name="ImportsBR", timezone="America/Sao_Paulo")
    with pytest.raises(ValueError):
        register_client(session, slug="importsbr", name="Other", timezone="America/Sao_Paulo")
    assert client.name == "ImportsBR"
    assert session.scalar(select(func.count()).select_from(Client)) == 1


def test_distinct_clients(session):
    a, _ = register_client(session, slug="importsbr", name="ImportsBR", timezone="America/Sao_Paulo")
    b, _ = register_client(session, slug="other", name="Other", timezone="America/Sao_Paulo")
    assert a.id != b.id


@pytest.mark.parametrize("values", [
    {"slug": "invalid slug", "name": "ImportsBR", "timezone": "America/Sao_Paulo"},
    {"slug": "importsbr", "name": " ", "timezone": "America/Sao_Paulo"},
    {"slug": "importsbr", "name": "ImportsBR", "timezone": "invalid timezone"},
])
def test_invalid_input(session, values):
    with pytest.raises(ValueError):
        register_client(session, **values)
    assert session.scalar(select(func.count()).select_from(Client)) == 0
