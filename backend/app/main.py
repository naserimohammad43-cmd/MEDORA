"""NOBATFLOW API bootstrap.

Only liveness/readiness endpoints are exposed at this stage. Business endpoints
must not be added until a verified authentication provider and tenant isolation
policy are implemented and tested.
"""
from __future__ import annotations

import os
from typing import Any

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

app = FastAPI(
    title="NOBATFLOW API",
    version="0.1.0",
    docs_url=None if os.getenv("APP_ENV") == "production" else "/docs",
    redoc_url=None if os.getenv("APP_ENV") == "production" else "/redoc",
)


@app.get("/health/live", include_in_schema=False)
def liveness() -> dict[str, str]:
    """Process liveness; does not expose configuration or secrets."""
    return {"status": "alive"}


@app.get("/health/ready", include_in_schema=False)
def readiness() -> Any:
    """Readiness requires a configured and reachable PostgreSQL database."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise HTTPException(status_code=503, detail="Database is not configured")

    try:
        with psycopg.connect(database_url, connect_timeout=3) as connection:
            connection.execute("SELECT 1")
    except Exception:
        # Deliberately do not return exception details or connection strings.
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "reason": "database_unavailable"},
        )

    return {"status": "ready"}
