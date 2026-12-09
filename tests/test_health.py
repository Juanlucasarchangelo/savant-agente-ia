from fastapi.testclient import TestClient

from app.api import health
from app.main import app


client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ready(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: True)
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_database_unavailable(monkeypatch):
    monkeypatch.setattr(health, "check_database", lambda: False)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["database"] == "unavailable"


def test_database_exception_does_not_expose_details(monkeypatch):
    def fail():
        raise RuntimeError("private connection details")

    monkeypatch.setattr(health, "check_database", fail)
    response = client.get("/ready")
    assert response.status_code == 503
    assert "private connection details" not in response.text
