# NOBATFLOW — pilot foundation

This branch contains the first database foundation for the NOBATFLOW clinic inquiry follow-up pilot.

## Scope
- Clinics and clinic staff roles (owner, manager, staff)
- Inquiry/lead tracking and follow-up scheduling
- Audit events for administrative actions
- Clinic-scoped relationships and indexes

## Pilot restrictions
Do not store patient phone numbers, medical records, diagnoses, photos, treatment notes, or other clinical information in this initial pilot. Use synthetic labels until security and legal review is complete.

## Not production-ready
This commit is a schema foundation only. It does not create a running server, login, hosted database, backup system, messaging integration, or payment flow.

Before real operational data:
1. Implement server-side authentication and role checks.
2. Derive clinic membership from the authenticated session; never trust a browser-supplied clinic_id.
3. Enforce tenant isolation on every query and add/test database row-level security.
4. Use HTTPS, secure sessions, rate limiting, audit logging, encrypted backups, restore tests, retention/deletion rules, and least-privilege access.
5. Obtain written clinic authorization and review applicable Iranian privacy, medical and hosting requirements.

## First pilot metrics
Inquiry count, overdue follow-ups, follow-up completion, bookings, and booking conversion rate.
