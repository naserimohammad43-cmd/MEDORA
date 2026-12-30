import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import LeadCreate, app, current_membership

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


def test_lead_label_is_trimmed_and_timezone_is_normalized():
    payload = LeadCreate(
        display_label="  Test lead  ",
        source="website",
        service_category="consultation",
        next_follow_up_at="2026-12-30T10:00:00+03:30",
        admin_note="  call back  ",
    )

    assert payload.display_label == "Test lead"
    assert payload.admin_note == "call back"
    assert payload.next_follow_up_at.isoformat() == "2026-12-30T06:30:00+00:00"


def test_whitespace_only_lead_label_is_rejected():
    with pytest.raises(ValidationError):
        LeadCreate(
            display_label="   ",
            source="website",
            service_category="consultation",
        )


def test_naive_follow_up_datetime_is_rejected():
    with pytest.raises(ValidationError):
        LeadCreate(
            display_label="Test lead",
            source="website",
            service_category="consultation",
            next_follow_up_at="2026-12-30T10:00:00",
        )


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, rows):
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params):
        if "SELECT id, clinic_id, role, display_name" in query:
            return FakeCursor(self.rows)
        return FakeCursor([])


@pytest.mark.parametrize("rows", [
    [
        {"id": "u1", "clinic_id": "c1", "role": "owner", "display_name": "Owner"},
        {"id": "u2", "clinic_id": "c2", "role": "staff", "display_name": "Staff"},
    ]
])
def test_multiple_active_clinic_memberships_are_rejected(monkeypatch, rows):
    monkeypatch.setenv("DATABASE_URL", "postgresql://not-used")
    monkeypatch.setattr(
        "app.main.psycopg.connect",
        lambda *args, **kwargs: FakeConnection(rows),
    )

    with pytest.raises(HTTPException) as exc:
        current_membership({"sub": "user-123"})

    assert exc.value.status_code == 409


def test_no_active_clinic_membership_is_forbidden(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://not-used")
    monkeypatch.setattr(
        "app.main.psycopg.connect",
        lambda *args, **kwargs: FakeConnection([]),
    )

    with pytest.raises(HTTPException) as exc:
        current_membership({"sub": "unknown-user"})

    assert exc.value.status_code == 403
    assert exc.value.detail == "No active clinic membership"


def test_membership_lookup_uses_verified_subject_parameter(monkeypatch):
    class RecordingConnection(FakeConnection):
        captured = None

        def execute(self, query, params):
            if "SELECT id, clinic_id, role, display_name" in query:
                self.captured = (query, params)
                return FakeCursor([{
                    "id": "u1", "clinic_id": "c1",
                    "role": "owner", "display_name": "Owner",
                }])
            return FakeCursor([])

    connection = RecordingConnection([])
    monkeypatch.setenv("DATABASE_URL", "postgresql://not-used")
    monkeypatch.setattr("app.main.psycopg.connect", lambda *args, **kwargs: connection)

    membership = current_membership({"sub": "verified-subject"})

    assert membership["clinic_id"] == "c1"
    assert connection.captured[1] == ("verified-subject",)
