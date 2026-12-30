from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_liveness_does_not_require_external_services():
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_protected_endpoint_fails_closed_when_auth_is_unconfigured(monkeypatch):
    monkeypatch.delenv("AUTH_JWKS_URL", raising=False)
    monkeypatch.delenv("AUTH_ISSUER", raising=False)
    monkeypatch.delenv("AUTH_AUDIENCE", raising=False)

    response = client.get("/api/me", headers={"Authorization": "Bearer arbitrary"})

    assert response.status_code == 503
    assert response.json()["detail"] == "Authentication is not configured"
