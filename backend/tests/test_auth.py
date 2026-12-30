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
    monkeypatch.setattr(auth, "_jwks_client", lambda url: FakeJwksClient())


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


@pytest.mark.parametrize("url", [
    "http://identity.example.test/jwks.json",
    "https://attacker.example.test/jwks.json",
    "https://identity.example.test:8443/jwks.json",
    "https://user@identity.example.test/jwks.json",
    "https://127.0.0.1/jwks.json",
])
def test_jwks_endpoint_must_be_https_and_match_issuer_host(monkeypatch, url):
    monkeypatch.setenv("AUTH_JWKS_URL", url)
    monkeypatch.setenv("AUTH_ISSUER", "https://identity.example.test/")
    monkeypatch.setenv("AUTH_AUDIENCE", "nobatflow-api")

    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token("Bearer signed.test.token")

    assert exc.value.status_code == 503
    assert exc.value.detail == "Authentication configuration is invalid"


def test_jwks_client_uses_short_network_timeout(monkeypatch):
    auth._jwks_client.cache_clear()
    client = auth._jwks_client("https://identity.example.test/jwks.json")
    assert client.timeout == 5
    auth._jwks_client.cache_clear()

# These tests exercise PyJWT's real signature and claim validation rather than
# replacing jwt.decode with a stub.
def _rsa_test_keys():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def _configure_real_jwt(monkeypatch, public_pem):
    configure_auth(monkeypatch)

    class RealSigningKey:
        key = public_pem

    class RealJwksClient:
        def get_signing_key_from_jwt(self, token):
            return RealSigningKey()

    monkeypatch.setattr(auth, "_jwks_client", lambda url: RealJwksClient())


def test_real_rs256_signature_and_claims_are_verified(monkeypatch):
    import time
    import jwt

    private_pem, public_pem = _rsa_test_keys()
    _configure_real_jwt(monkeypatch, public_pem)
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "user-123",
            "iss": "https://identity.example.test/",
            "aud": "nobatflow-api",
            "iat": now,
            "exp": now + 300,
        },
        private_pem,
        algorithm="RS256",
    )

    claims = auth.verify_bearer_token("Bearer " + token)

    assert claims["sub"] == "user-123"


@pytest.mark.parametrize("overrides", [
    {"iss": "https://attacker.example.test/"},
    {"aud": "another-api"},
    {"exp": 1},
    {"iat": 4_000_000_000},
    {"sub": ""},
])
def test_real_rs256_rejects_invalid_claims(monkeypatch, overrides):
    import time
    import jwt

    private_pem, public_pem = _rsa_test_keys()
    _configure_real_jwt(monkeypatch, public_pem)
    now = int(time.time())
    payload = {
        "sub": "user-123",
        "iss": "https://identity.example.test/",
        "aud": "nobatflow-api",
        "iat": now,
        "exp": now + 300,
    }
    payload.update(overrides)
    token = jwt.encode(payload, private_pem, algorithm="RS256")

    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token("Bearer " + token)

    assert exc.value.status_code == 401


def test_real_jwt_rejects_missing_required_claim(monkeypatch):
    import time
    import jwt

    private_pem, public_pem = _rsa_test_keys()
    _configure_real_jwt(monkeypatch, public_pem)
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "user-123",
            "iss": "https://identity.example.test/",
            "aud": "nobatflow-api",
            "iat": now,
        },
        private_pem,
        algorithm="RS256",
    )

    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token("Bearer " + token)

    assert exc.value.status_code == 401


def test_real_jwt_rejects_non_rs256_algorithm(monkeypatch):
    import time
    import jwt

    _, public_pem = _rsa_test_keys()
    _configure_real_jwt(monkeypatch, public_pem)
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": "user-123",
            "iss": "https://identity.example.test/",
            "aud": "nobatflow-api",
            "iat": now,
            "exp": now + 300,
        },
        "test-only-hmac-key-at-least-32-bytes-long",
        algorithm="HS256",
    )

    with pytest.raises(HTTPException) as exc:
        auth.verify_bearer_token("Bearer " + token)

    assert exc.value.status_code == 401

