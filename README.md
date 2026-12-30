# NOBATFLOW — pilot foundation

NOBATFLOW is a clinic inquiry follow-up tool. This branch contains an early API,
PostgreSQL tenant-isolation foundation, and automated security/API tests.

## Implemented in this branch

- FastAPI backend with `GET /api/me`, `GET /api/leads`, and `POST /api/leads`.
- RS256 JWT verification against a configured JWKS endpoint.
- Active clinic membership lookup from the verified identity subject.
- PostgreSQL row-level security (RLS) for clinic users, leads, and follow-up events.
- Tenant-consistency foreign keys and indexes.
- Automated unit, API, and PostgreSQL RLS tests in GitHub Actions.
- Least-privilege runtime grants template at `database/runtime_grants.sql`.

## Not yet deployed

There is no running public API, hosted production database, configured identity
provider, live clinic login, automated messaging, payment integration, or
production backup/restore service. The JWT verifier is implemented but cannot
authenticate real users until an identity provider is selected and configured.

## Pilot data restrictions

Use synthetic inquiry labels only. Do not enter patient phone numbers, diagnoses,
medical records, photographs, treatment notes, or other clinical information
until the security, legal, hosting, access-control, retention, and backup
requirements have been reviewed and approved in writing.

## Deployment prerequisites

1. Select an identity provider that supports RS256 access tokens and JWKS.
2. Select a PostgreSQL host and confirm data location, access controls, backups,
   restore capability, and applicable Iranian legal/medical requirements.
3. Provision a dedicated database runtime role. It must not be a superuser,
   table owner, or have `BYPASSRLS`.
4. Apply `database/schema.sql` as a migration/owner role, then apply
   `database/runtime_grants.sql` after provisioning the runtime role.
5. Configure `DATABASE_URL`, `AUTH_ISSUER`, `AUTH_AUDIENCE`, and
   `AUTH_JWKS_URL` as deployment secrets. Never commit credentials.
6. Verify HTTPS, rate limits, audit logging, backups, restore tests, and
   tenant-isolation behavior before any real operational data is considered.

No paid service should be activated without explicit approval.

## Pilot metrics

- New inquiries
- Overdue and completed follow-ups
- Bookings
- Inquiry-to-booking conversion rate

See `backend/README.md` for backend setup and current limitations.
