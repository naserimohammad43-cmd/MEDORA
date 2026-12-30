import pytest
from fastapi import HTTPException

from app import auth


class FakeSigningKey:
    key = "test-public-key"


class FakeJwksClient:
    def get_signing_key_from_jwt(self, token):
        assert token == "signed.test.token"
        return FakeSigningKey()


def configure_auth(monkeypatch):
    monkeypatch.setenv("AUTH_JWKS_URL", "https://identity.example.test/.well-known/jwks.json")
    monkeypatch.setenv("AUTH_ISSUER", "https://identity.example.test/")
    monkeypatch.setenv("AUTH_AUDIENCE", "nobatflow-api")
    monkeypatch.setattr(auth, "_jwks_client", lambda: FakeJwksClient())


def test_auth_not_configured_fails_closed(monkeypatch):
    monkeypatch.delenv("AUTH_JWKS_URL", raising=False)
    monkeypatch.delenv("AUTH_ISSUER", raising=False)
    monkeypatch.delenv("AUTH_AUDIENCE", raising=False)

    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token("Bearer signed.test.token")

    assert exc.value.status_code == 503


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer "])
def test_missing_or_malformed_bearer_is_rejected(monkeypatch, header):
    configure_auth(monkeypatch)

    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token(header)

    assert exc.value.status_code == 401


def test_oversized_token_is_rejected(monkeypatch):
    configure_auth(monkeypatch)

    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token("Bearer " + ("x" * 16385))

    assert exc.value.status_code == 401


def test_valid_token_returns_verified_claims(monkeypatch):
    configure_auth(monkeypatch)
    expected = {
        "sub": "user-123",
        "iss": "https://identity.example.test/",
        "aud": "nobatflow-api",
    }
    monkeypatch.setattr(auth.jwt, "decode", lambda *args, **kwargs: expected)

    claims = auth.verify_bearer_token("Bearer signed.test.token")

    assert claims == expected


def test_invalid_token_is_rejected_without_provider_details(monkeypatch):
    configure_auth(monkeypatch)

    def reject(*args, **kwargs):
        raise ValueError("sensitive provider detail")

    monkeypatch.setattr(auth.jwt, "decode", reject)
    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token("Bearer signed.test.token")

    assert exc.value.status_code == 401
    assert exc.value.detail == "Invalid access token"
