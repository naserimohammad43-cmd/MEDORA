-- Apply as the schema/migration owner after database/schema.sql.
-- Provision the runtime login separately through the deployment platform:
--   CREATE ROLE nobatflow_runtime LOGIN NOSUPERUSER NOBYPASSRLS;
-- Grant CONNECT on the target database to this role during provisioning.
-- Never store its password or DATABASE_URL in source control.

GRANT USAGE ON SCHEMA public TO nobatflow_runtime;

-- Membership resolution and tenant-scoped lead operations.
GRANT SELECT ON TABLE clinic_users TO nobatflow_runtime;
GRANT SELECT, INSERT ON TABLE leads TO nobatflow_runtime;
GRANT INSERT ON TABLE follow_up_events TO nobatflow_runtime;

-- The role must not own these tables, be superuser, or have BYPASSRLS.
