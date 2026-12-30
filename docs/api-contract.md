# NOBATFLOW pilot API contract (draft)

All endpoints require an authenticated session. The server derives clinic_id from verified membership; clients must not select another clinic by sending an ID.

- GET /api/leads?status=&q=
- POST /api/leads
- PATCH /api/leads/:id
- POST /api/leads/:id/events
- GET /api/dashboard/summary

Lead fields: display_label, source, service_category, status, next_follow_up_at, admin_note.

Roles:
- owner: manage staff and all clinic leads
- manager: manage clinic leads and view reports
- staff: create and update leads within the clinic

No phone numbers or clinical data in this pilot contract. Validate every field server-side, log administrative changes, and return only the minimum necessary data.
