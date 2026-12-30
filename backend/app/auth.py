"""Provider-neutral verification of signed JWT access tokens."""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import jwt
from fastapi import Header, HTTPException
from jwt import PyJWKClient


@lru_cache(maxsize=1)
def _jwks_client() -> PyJWKClient:
    url = os.getenv("AUTH_JWKS_URL")
    if not url:
        raise RuntimeError("Authentication is not configured")
    return PyJWKClient(url, cache_keys=True, lifespan=300)


def verify_bearer_token(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    issuer = os.getenv("AUTH_ISSUER")
    audience = os.getenv("AUTH_AUDIENCE")
    if not issuer or not audience or not os.getenv("AUTH_JWKS_URL"):
        raise HTTPException(status_code=503, detail="Authentication is not configured")

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")

    token = authorization[7:].strip()
    if not token or len(token) > 16384:
        raise HTTPException(status_code=401, detail="Invalid access token")

    try:
        signing_key = _jwks_client().get_signing_key_from_jwt(token).key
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
