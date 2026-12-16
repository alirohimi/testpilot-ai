# Release QA operator console

Approved scope: an authenticated, mobile-friendly console for the synthetic demo. Save project name, demo scenario, retry limit and dry-run report configuration, start checks, and inspect persistent history and evidence.

1. Define and test operator authorization explicitly. The existing authenticated user model does not expose an operator role. Restrict access by a server-side operator allowlist and test unauthenticated, unauthorized and cross-user access.
2. Add validated, persistent configuration and run metadata. Keep artifacts outside static directories. Test persistence across reloads and reject invalid or unsupported settings.
3. Adapt the bounded demo runner to honor a retry limit of zero or one. Capture a configuration snapshot per run. Test concurrent duplicate build requests, timeout and every verdict.
4. Provide authenticated endpoints for starting runs, polling status, listing history and viewing allowlisted artifacts. Verify path traversal and ownership boundaries.
5. Add a responsive console linked from the existing UI. Exercise save, reload, run, polling, history and screenshots with a real browser at phone width.
6. Run targeted and regression tests, document local setup and limitations, and verify no secrets or output artifacts are tracked.
