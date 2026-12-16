# Database role credential remediation

The historical migration contained a literal password for `testpilot_app`. Treat it as exposed. The repository history still contains it. Editing the migration prevents future installations from applying that value, but does not rotate a credential already applied to a database. Do not replay the old migration.

## New installations

Apply the current schema migration with an administrative migration identity. In a trusted interactive PostgreSQL administrative session, use the client's `\password testpilot_app` command to set a unique strong password. Enter it through the hidden prompt. Do not put it in migration files, command arguments, shell history, logs, or tickets. Store it in the deployment's secret manager and configure the app's `DATABASE_URL` there. Use TLS and restrict access to the database.

The runtime role receives explicit table and sequence grants. The migration no longer grants schema creation or blanket future-object privileges. Apply future schema changes with the migration identity and grant the specific access they need. Existing deployments may have earlier schema and default privileges that this revised migration does not revoke. Audit these and privileges inherited through `PUBLIC` or role membership before making targeted changes.

The schema enables row-level security with policies for the `authenticated` role. The `testpilot_app` role does not automatically receive those policies. Confirm the intended access model and test normal operations under the runtime identity. Do not work around a denied operation by granting a bypass role.

The existing application invokes `create_all` at startup. Provision the schema before starting the app and verify its startup with the restricted role. Schema changes must run under the migration identity.

## Existing installations

Identify each Supabase project and environment where this migration was applied, each consumer of `testpilot_app`, and the owner of their secret store. Repository references alone cannot establish which deployed services use the role. Consider the role compromised until the owner verifies otherwise.

Coordinate a rotation window. Establish a replacement credential or a second least-privileged role where the provider supports it, update each consumer through its secret store, and verify connectivity and expected data access. Then revoke or replace the exposed credential and terminate old sessions where appropriate. A direct password change on the existing role can interrupt consumers until their configuration is updated. Audit grants and memberships separately before revocation. Review provider logs and assess historical repository exposure with the owner. Handle any Git history remediation separately after rotation.

The local change does not connect to a provider, rotate credentials, modify deployed services, or remove the historical value from Git.
