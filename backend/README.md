# NOBATFLOW API bootstrap

This is an initial service bootstrap, not a production-ready clinic application.

## Run locally

From the `backend` directory:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The liveness endpoint is available at `/health/live`. Readiness at
`/health/ready` returns 503 until a PostgreSQL `DATABASE_URL` is configured
and reachable.

## Current boundary

Only health endpoints are implemented. There are deliberately no lead, user,
clinic, or messaging endpoints yet.

Before those endpoints are added, the project must select and validate an
authentication provider, verify tokens server-side, derive clinic membership
from the verified identity, enforce tenant isolation in every database query,
and add automated authorization tests. Never trust a browser-supplied
`clinic_id`.

Do not place patient contact details, medical records, diagnoses, photographs,
or treatment notes in this pilot. Use synthetic data until written clinic
authorization, privacy review, secure hosting, backups, and restore tests are
complete.
