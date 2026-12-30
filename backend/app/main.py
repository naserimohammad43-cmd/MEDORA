"""NOBATFLOW API with verified identity and tenant-scoped lead operations."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Literal

import psycopg
from psycopg.rows import dict_row
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from .auth import verify_bearer_token

app = FastAPI(
    title="NOBATFLOW API",
    version="0.2.1",
    docs_url=None if os.getenv("APP_ENV") == "production" else "/docs",
    redoc_url=None if os.getenv("APP_ENV") == "production" else "/redoc",
)


def database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        raise HTTPException(status_code=503, detail="Database is not configured")
    return value


def current_membership(claims: dict[str, Any] = Depends(verify_bearer_token)) -> dict[str, Any]:
    """Resolve one unambiguous active clinic membership from the verified subject."""
    try:
        with psycopg.connect(database_url(), connect_timeout=3, row_factory=dict_row) as conn:
            conn.execute("SELECT set_config('app.auth_subject', %s, true)", (claims["sub"],))
            memberships = conn.execute(
                """SELECT id, clinic_id, role, display_name
                   FROM clinic_users
                   WHERE auth_subject = %s AND active = TRUE
                   ORDER BY created_at ASC LIMIT 2""",
                (claims["sub"],),
            ).fetchall()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail="Identity lookup unavailable") from None

    if not memberships:
        raise HTTPException(status_code=403, detail="No active clinic membership")
    if len(memberships) > 1:
        # Never silently select a tenant when the subject belongs to multiple clinics.
        raise HTTPException(status_code=409, detail="Multiple clinic memberships require clinic selection")
    return dict(memberships[0])


def tenant_connection(membership: dict[str, Any]):
    conn = psycopg.connect(database_url(), connect_timeout=3, row_factory=dict_row)
    try:
        conn.execute("SELECT set_config('app.clinic_id', %s, true)", (str(membership["clinic_id"]),))
        return conn
    except Exception:
        conn.close()
        raise


class LeadCreate(BaseModel):
    display_label: str = Field(min_length=2, max_length=80)
    source: Literal["instagram", "phone", "website", "referral", "other"]
    service_category: Literal["hair_transplant", "skin_beauty", "consultation", "other"]
    status: Literal["new", "follow_up", "booked", "closed"] = "new"
    next_follow_up_at: datetime | None = None
    admin_note: str = Field(default="", max_length=180)

    @field_validator("display_label")
    @classmethod
    def normalize_display_label(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("display_label must contain at least 2 non-space characters")
        return value

    @field_validator("admin_note")
    @classmethod
    def normalize_admin_note(cls, value: str) -> str:
        return value.strip()

    @field_validator("next_follow_up_at")
    @classmethod
    def require_timezone_for_follow_up(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("next_follow_up_at must include a timezone")
        return value.astimezone(timezone.utc) if value is not None else None


@app.get("/health/live", include_in_schema=False)
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/health/ready", include_in_schema=False)
def readiness() -> Any:
    try:
        with psycopg.connect(database_url(), connect_timeout=3) as connection:
            connection.execute("SELECT 1")
    except HTTPException:
        raise
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready", "reason": "database_unavailable"})
    return {"status": "ready"}


@app.get("/api/me")
def me(membership: dict[str, Any] = Depends(current_membership)) -> dict[str, Any]:
    return {
        "user_id": str(membership["id"]),
        "clinic_id": str(membership["clinic_id"]),
        "role": membership["role"],
        "display_name": membership["display_name"],
    }


@app.get("/api/leads")
def list_leads(
    status: Literal["new", "follow_up", "booked", "closed"] | None = None,
    q: str | None = Query(default=None, max_length=80),
    membership: dict[str, Any] = Depends(current_membership),
) -> list[dict[str, Any]]:
    sql = """SELECT id, display_label, source, service_category, status,
                    next_follow_up_at, admin_note, created_at, updated_at
             FROM leads WHERE TRUE"""
    params: list[Any] = []
    if status:
        sql += " AND status = %s"
        params.append(status)
    if q:
        sql += " AND display_label ILIKE %s"
        params.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    sql += " ORDER BY created_at DESC LIMIT 200"
    try:
        with tenant_connection(membership) as conn:
            rows = conn.execute(sql, params).fetchall()
    except Exception:
        raise HTTPException(status_code=503, detail="Lead query unavailable") from None
    return [dict(row) for row in rows]


@app.post("/api/leads", status_code=201)
def create_lead(
    payload: LeadCreate,
    membership: dict[str, Any] = Depends(current_membership),
) -> dict[str, Any]:
    if membership["role"] not in ("owner", "manager", "staff"):
        raise HTTPException(status_code=403, detail="Insufficient role")
    try:
        with tenant_connection(membership) as conn:
            row = conn.execute(
                """INSERT INTO leads
                   (clinic_id, created_by, display_label, source, service_category,
                    status, next_follow_up_at, admin_note)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                   RETURNING id, display_label, source, service_category, status,
                             next_follow_up_at, admin_note, created_at, updated_at""",
                (
                    membership["clinic_id"], membership["id"], payload.display_label,
                    payload.source, payload.service_category, payload.status,
                    payload.next_follow_up_at, payload.admin_note,
                ),
            ).fetchone()
            conn.execute(
                """INSERT INTO follow_up_events
                   (clinic_id, lead_id, actor_id, event_type, detail)
                   VALUES (%s, %s, %s, 'created', 'Lead created')""",
                (membership["clinic_id"], row["id"], membership["id"]),
            )
    except psycopg.errors.IntegrityError:
        # Constraint conflicts are client-visible conflicts, not database outages.
        raise HTTPException(status_code=409, detail="Lead conflicts with existing data") from None
    except psycopg.Error:
        raise HTTPException(status_code=503, detail="Lead creation unavailable") from None
    return dict(row)
