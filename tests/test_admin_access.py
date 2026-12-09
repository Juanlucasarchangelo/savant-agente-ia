import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.accounts.models import AdminSession, AdminUser
from app.api import admin
from app.database.connection import Base, get_db
from app.main import app


@pytest.fixture
def browser(monkeypatch):
    monkeypatch.setattr(admin.settings, "app_env", "development")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    def override():
        with session_factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 12345)) as client:
            client.headers["Origin"] = "http://127.0.0.1:8000"
            yield client, session_factory
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


PAYLOAD = {"name": "Administrador Teste", "email": "admin@example.com", "password": "SenhaDeTeste2026", "confirmation": "SenhaDeTeste2026"}


def test_first_access(browser):
    client, factory = browser
    assert "IMBR SAVANT" in client.get("/").text
    assert client.get("/admin/state").json() == {"mode": "setup"}
    response = client.post("/admin/setup", json=PAYLOAD)
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    assert client.get("/admin/state").json()["mode"] == "dashboard"
    with factory() as db:
        user = db.scalar(select(AdminUser))
        session = db.scalar(select(AdminSession))
        assert user.password_hash != PAYLOAD["password"]
        assert session.token_hash != client.cookies.get(admin.COOKIE)
    assert client.post("/admin/setup", json=PAYLOAD).status_code == 409


def test_login_logout(browser):
    client, _ = browser
    client.post("/admin/setup", json=PAYLOAD)
    assert client.post("/admin/logout", json={}).status_code == 200
    assert client.get("/admin/state").json() == {"mode": "login"}
    assert client.post("/admin/login", json={"email": PAYLOAD["email"], "password": "wrong"}).status_code == 401
    assert client.post("/admin/login", json={"email": PAYLOAD["email"], "password": PAYLOAD["password"]}).status_code == 200
    assert client.get("/admin/state").json()["mode"] == "dashboard"


def test_setup_validation(browser):
    client, _ = browser
    assert client.post("/admin/setup", json={**PAYLOAD, "confirmation": "SenhaDiferente2026"}).status_code == 422
    assert client.post("/admin/setup", json={**PAYLOAD, "email": "invalid"}).status_code == 422
    assert client.get("/admin/state").json() == {"mode": "setup"}


def test_origin_and_production(browser, monkeypatch):
    client, _ = browser
    assert client.post("/admin/setup", json=PAYLOAD, headers={"Origin": "https://other.example"}).status_code == 403
    monkeypatch.setattr(admin.settings, "app_env", "production")
    assert client.get("/").status_code == 403
    assert client.post("/admin/setup", json=PAYLOAD).status_code == 403
