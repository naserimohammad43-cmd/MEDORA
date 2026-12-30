"""Provider-neutral verification of signed JWT access tokens."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Any
from urllib.parse import urlparse

import jwt
from fastapi import Header, HTTPException
from jwt import PyJWKClient


def _validate_jwks_url(url: str, issuer: str) -> None:
    """Require a TLS JWKS endpoint on the configured issuer host."""
    try:
        endpoint = urlparse(url)
        issuer_url = urlparse(issuer)
        valid = (
            endpoint.scheme == "https"
            and bool(endpoint.hostname)
            and endpoint.hostname.lower() == (issuer_url.hostname or "").lower()
            and endpoint.username is None
            and endpoint.password is None
            and endpoint.port in (None, 443)
            and not endpoint.fragment
            and issuer_url.scheme == "https"
            and bool(issuer_url.hostname)
        )
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError("Authentication JWKS URL is invalid")


@lru_cache(maxsize=1)
def _jwks_client(url: str) -> PyJWKClient:
    return PyJWKClient(url, cache_keys=True, lifespan=300, timeout=5)


def verify_bearer_token(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    issuer = os.getenv("AUTH_ISSUER")
    audience = os.getenv("AUTH_AUDIENCE")
    jwks_url = os.getenv("AUTH_JWKS_URL")
    if not issuer or not audience or not jwks_url:
        raise HTTPException(status_code=503, detail="Authentication is not configured")

    try:
        _validate_jwks_url(jwks_url, issuer)
    except RuntimeError:
        raise HTTPException(status_code=503, detail="Authentication configuration is invalid") from None

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")

    token = authorization[7:].strip()
    if not token or len(token) > 16384:
        raise HTTPException(status_code=401, detail="Invalid access token")

    try:
        signing_key = _jwks_client(jwks_url).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
            leeway=30,
        )
    except Exception:
        # Do not leak token parsing, key, or provider details to the client.
        raise HTTPException(status_code=401, detail="Invalid access token") from None

    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject or len(subject) > 255:
        raise HTTPException(status_code=401, detail="Invalid access token")
    return claims
