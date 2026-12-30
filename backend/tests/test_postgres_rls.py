"""PostgreSQL integration tests for tenant isolation.

These tests use a disposable PostgreSQL database and a non-owner runtime role.
Set TEST_DATABASE_URL to enable them; otherwise they are skipped locally.
"""
from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row


DATABASE_URL = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not DATABASE_URL,
    reason="TEST_DATABASE_URL is not configured",
)


@pytest.fixture(scope="module")
def seeded_database():
    # CI supplies a fresh, disposable PostgreSQL service database.
    schema_path = Path(__file__).resolve().parents[2] / "database" / "schema.sql"
    schema_sql = schema_path.read_text(encoding="utf-8")
    runtime_role = "nobatflow_rls_runtime"

    with psycopg.connect(DATABASE_URL, autocommit=True) as admin:
        admin.execute(schema_sql)
        admin.execute(
            f"""
            DO $$
            BEGIN
              IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{runtime_role}') THEN
                CREATE ROLE {runtime_role} NOLOGIN NOSUPERUSER NOBYPASSRLS;
              END IF;
            END
            $$;
            """
        )
        admin.execute(f"GRANT USAGE ON SCHEMA public TO {runtime_role}")
        admin.execute(
            f"GRANT SELECT ON clinic_users TO {runtime_role}"
        )
        admin.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON leads TO {runtime_role}"
        )
        admin.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON follow_up_events TO {runtime_role}"
        )

        clinic_a, clinic_b = uuid4(), uuid4()
        user_a, user_b = uuid4(), uuid4()
        lead_a, lead_b = uuid4(), uuid4()
        admin.execute(
            "INSERT INTO clinics (id, name) VALUES (%s, %s), (%s, %s)",
            (clinic_a, "Clinic A", clinic_b, "Clinic B"),
        )
        admin.execute(
            """
            INSERT INTO clinic_users (id, clinic_id, auth_subject, display_name, role)
            VALUES (%s, %s, %s, 'Owner A', 'owner'),
                   (%s, %s, %s, 'Owner B', 'owner')
            """,
            (user_a, clinic_a, "subject-a", user_b, clinic_b, "subject-b"),
        )
        admin.execute(
            """
            INSERT INTO leads
              (id, clinic_id, created_by, display_label, source, service_category)
            VALUES (%s, %s, %s, 'Synthetic A', 'website', 'consultation'),
                   (%s, %s, %s, 'Synthetic B', 'website', 'consultation')
            """,
            (lead_a, clinic_a, user_a, lead_b, clinic_b, user_b),
        )
        admin.execute(
            """
            INSERT INTO follow_up_events
              (clinic_id, lead_id, actor_id, event_type, detail)
            VALUES (%s, %s, %s, 'created', 'Synthetic event A'),
                   (%s, %s, %s, 'created', 'Synthetic event B')
            """,
            (clinic_a, lead_a, user_a, clinic_b, lead_b, user_b),
        )

    yield {
        "clinic_a": clinic_a,
        "clinic_b": clinic_b,
        "user_a": user_a,
        "user_b": user_b,
        "lead_a": lead_a,
        "lead_b": lead_b,
        "runtime_role": runtime_role,
    }


def runtime_connection():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def test_rls_isolates_tenant_reads_and_blocks_cross_tenant_writes(seeded_database):
    data = seeded_database
    with runtime_connection() as conn:
        with conn.transaction():
            conn.execute(f"SET LOCAL ROLE {data['runtime_role']}")
            conn.execute(
                "SELECT set_config('app.clinic_id', %s, true)",
                (str(data["clinic_a"]),),
            )
            visible = conn.execute(
                "SELECT id, display_label FROM leads ORDER BY display_label"
            ).fetchall()
            assert [row["id"] for row in visible] == [data["lead_a"]]

            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with conn.transaction():
                    conn.execute(
                        """
                        INSERT INTO leads
                          (clinic_id, created_by, display_label, source, service_category)
                        VALUES (%s, %s, 'Cross tenant attempt', 'website', 'consultation')
                        """,
                        (data["clinic_b"], data["user_b"]),
                    )

            events = conn.execute(
                "SELECT detail FROM follow_up_events ORDER BY detail"
            ).fetchall()
            assert [row["detail"] for row in events] == ["Synthetic event A"]

            conn.execute(
                "SELECT set_config('app.clinic_id', '', true)"
            )
            assert conn.execute("SELECT id FROM leads").fetchall() == []


def test_rls_limits_clinic_user_lookup_to_verified_subject(seeded_database):
    data = seeded_database
    with runtime_connection() as conn:
        with conn.transaction():
            conn.execute(f"SET LOCAL ROLE {data['runtime_role']}")
            conn.execute(
                "SELECT set_config('app.auth_subject', %s, true)",
                ("subject-a",),
            )
            visible = conn.execute(
                "SELECT id, clinic_id FROM clinic_users ORDER BY id"
            ).fetchall()
            assert [row["id"] for row in visible] == [data["user_a"]]

def test_runtime_role_is_not_owner_superuser_or_bypassrls(seeded_database):
    data = seeded_database
    with runtime_connection() as conn:
        role = conn.execute(
            """
            SELECT r.rolsuper, r.rolbypassrls,
                   pg_get_userbyid(c.relowner) AS table_owner
            FROM pg_roles r
            CROSS JOIN pg_class c
            WHERE r.rolname = %s AND c.relname = 'leads'
            """,
            (data["runtime_role"],),
        ).fetchone()
        assert role is not None
        assert role["rolsuper"] is False
        assert role["rolbypassrls"] is False
        assert role["table_owner"] != data["runtime_role"]


def test_all_tenant_tables_have_forced_row_level_security(seeded_database):
    with runtime_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity
            FROM pg_class c
            WHERE c.relname IN ('clinic_users', 'leads', 'follow_up_events')
            """
        ).fetchall()
    assert len(rows) == 3
    assert all(row["relrowsecurity"] and row["relforcerowsecurity"] for row in rows)


def test_missing_tenant_context_cannot_read_or_write(seeded_database):
    data = seeded_database
    with runtime_connection() as conn:
        with conn.transaction():
            conn.execute(f"SET LOCAL ROLE {data['runtime_role']}")
            assert conn.execute("SELECT id FROM leads").fetchall() == []
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(
                    """
                    INSERT INTO leads
                      (clinic_id, created_by, display_label, source, service_category)
                    VALUES (%s, %s, 'No context', 'website', 'consultation')
                    """,
                    (data["clinic_a"], data["user_a"]),
                )


def test_cross_tenant_update_and_delete_cannot_mutate_other_clinic(seeded_database):
    data = seeded_database
    with runtime_connection() as conn:
        with conn.transaction():
            conn.execute(f"SET LOCAL ROLE {data['runtime_role']}")
            conn.execute(
                "SELECT set_config('app.clinic_id', %s, true)",
                (str(data["clinic_a"]),),
            )
            updated = conn.execute(
                "UPDATE leads SET admin_note = 'tampered' WHERE id = %s RETURNING id",
                (data["lead_b"],),
            ).fetchall()
            deleted = conn.execute(
                "DELETE FROM leads WHERE id = %s RETURNING id",
                (data["lead_b"],),
            ).fetchall()
            assert updated == []
            assert deleted == []

def test_cross_tenant_follow_up_event_update_and_delete_are_blocked(seeded_database):
    data = seeded_database
    with runtime_connection() as conn:
        with conn.transaction():
            conn.execute(f"SET LOCAL ROLE {data['runtime_role']}")
            conn.execute(
                "SELECT set_config('app.clinic_id', %s, true)",
                (str(data["clinic_a"]),),
            )
            updated = conn.execute(
                "UPDATE follow_up_events SET detail = 'tampered' "
                "WHERE lead_id = %s RETURNING id",
                (data["lead_b"],),
            ).fetchall()
            deleted = conn.execute(
                "DELETE FROM follow_up_events WHERE lead_id = %s RETURNING id",
                (data["lead_b"],),
            ).fetchall()
            assert updated == []
            assert deleted == []


def test_missing_tenant_context_cannot_read_follow_up_events(seeded_database):
    data = seeded_database
    with runtime_connection() as conn:
        with conn.transaction():
            conn.execute(f"SET LOCAL ROLE {data['runtime_role']}")
            assert conn.execute(
                "SELECT id FROM follow_up_events"
            ).fetchall() == []

