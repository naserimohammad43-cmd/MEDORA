# NOBATFLOW API

## Implemented
- Signed JWT verification using a provider JWKS endpoint (RS256 only).
- Issuer, audience, expiry, issued-at and subject validation.
- Active clinic membership resolved from the database using the verified subject.
- PostgreSQL row-level security for clinic users, leads and follow-up events.
- `GET /api/me`, `GET /api/leads`, and `POST /api/leads`.
- Health endpoints at `/health/live` and `/health/ready`.

## Configuration
Set `DATABASE_URL`, `AUTH_JWKS_URL`, `AUTH_ISSUER`, and `AUTH_AUDIENCE`
in the deployment environment. The API intentionally returns 503 for protected
operations until authentication and database settings are configured.

The identity provider must issue a signed RS256 access token with a stable
`sub` claim. Provision each permitted subject in `clinic_users` through a
trusted administrative process. A browser-supplied clinic identifier is never
accepted as authorization.

## Database role requirements
The runtime database role must not be a superuser, must not have
`BYPASSRLS`, and must not own the protected tables. Apply the schema using a
separate migration/owner role, then run the API using a least-privilege role.
Otherwise PostgreSQL RLS may be bypassed.

## Important current limitation
Membership resolution requires exactly one active clinic membership for a subject.
If more than one is found, the API returns HTTP 409 rather than silently choosing
a tenant. Add an explicit, authenticated clinic-switch workflow before enabling
multi-clinic accounts. Do not infer or accept a clinic ID from an untrusted client.

## Pilot data restrictions
Use synthetic lead labels only. Do not store patient phone numbers, diagnoses,
medical records, photographs, treatment notes, or other clinical information
until legal review, written authorization, secure hosting, backup/restore tests,
retention rules and access reviews are complete.

## Tests
Run the unit and API smoke tests from the `backend` directory:

```bash
pip install -r requirements.txt
pytest -q
```

These tests use mocked identity/database boundaries. They do not replace
PostgreSQL integration tests, RLS tests with a non-owner runtime role, or
end-to-end tests against the selected identity provider.

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
