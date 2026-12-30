BEGIN;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE clinics (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 2 AND 120),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE clinic_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  clinic_id UUID NOT NULL REFERENCES clinics(id) ON DELETE CASCADE,
  auth_subject TEXT NOT NULL,
  display_name TEXT NOT NULL CHECK (length(trim(display_name)) BETWEEN 2 AND 80),
  role TEXT NOT NULL CHECK (role IN ('owner','manager','staff')),
  active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (clinic_id, auth_subject),
  UNIQUE (id, clinic_id)
);

CREATE TABLE leads (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  clinic_id UUID NOT NULL REFERENCES clinics(id) ON DELETE CASCADE,
  created_by UUID NOT NULL,
  display_label TEXT NOT NULL CHECK (length(trim(display_label)) BETWEEN 2 AND 80),
  source TEXT NOT NULL CHECK (source IN ('instagram','phone','website','referral','other')),
  service_category TEXT NOT NULL CHECK (service_category IN ('hair_transplant','skin_beauty','consultation','other')),
  status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','follow_up','booked','closed')),
  next_follow_up_at TIMESTAMPTZ,
  admin_note VARCHAR(180) NOT NULL DEFAULT '',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (id, clinic_id),
  FOREIGN KEY (created_by, clinic_id) REFERENCES clinic_users(id, clinic_id)
);

CREATE INDEX leads_clinic_status_idx ON leads (clinic_id, status);
CREATE INDEX leads_clinic_followup_idx ON leads (clinic_id, next_follow_up_at) WHERE next_follow_up_at IS NOT NULL;
CREATE INDEX leads_clinic_created_idx ON leads (clinic_id, created_at DESC);

CREATE TABLE follow_up_events (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  clinic_id UUID NOT NULL REFERENCES clinics(id) ON DELETE CASCADE,
  lead_id UUID NOT NULL,
  actor_id UUID NOT NULL,
  event_type TEXT NOT NULL CHECK (event_type IN ('created','status_changed','follow_up_scheduled','note_updated','marked_booked','closed')),
  detail TEXT NOT NULL DEFAULT '' CHECK (length(detail) <= 240),
  occurred_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (lead_id, clinic_id) REFERENCES leads(id, clinic_id) ON DELETE CASCADE,
  FOREIGN KEY (actor_id, clinic_id) REFERENCES clinic_users(id, clinic_id)
);

CREATE INDEX followup_clinic_time_idx ON follow_up_events (clinic_id, occurred_at DESC);
CREATE INDEX followup_lead_time_idx ON follow_up_events (lead_id, occurred_at DESC);

-- RLS is a second tenant-isolation layer. The application must set these
-- transaction-local values only after verifying the signed identity.
ALTER TABLE clinic_users ENABLE ROW LEVEL SECURITY;
ALTER TABLE clinic_users FORCE ROW LEVEL SECURITY;
ALTER TABLE leads ENABLE ROW LEVEL SECURITY;
ALTER TABLE leads FORCE ROW LEVEL SECURITY;
ALTER TABLE follow_up_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE follow_up_events FORCE ROW LEVEL SECURITY;

CREATE POLICY clinic_users_self_lookup ON clinic_users
  FOR SELECT
  USING (auth_subject = current_setting('app.auth_subject', true));

CREATE POLICY leads_tenant_isolation ON leads
  USING (clinic_id = NULLIF(current_setting('app.clinic_id', true), '')::uuid)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.clinic_id', true), '')::uuid);

CREATE POLICY followup_tenant_isolation ON follow_up_events
  USING (clinic_id = NULLIF(current_setting('app.clinic_id', true), '')::uuid)
  WITH CHECK (clinic_id = NULLIF(current_setting('app.clinic_id', true), '')::uuid);

COMMIT;
