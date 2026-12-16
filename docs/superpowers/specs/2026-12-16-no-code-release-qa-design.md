# Browser-first Release QA design

Owner completes one-time setup without shared defaults, creates a workspace and invites operators. Operators create projects, approve staging targets, add protected test credentials, build and validate three journeys with a constrained step builder, run checks, and approve results for sharing. Clients can only read approved results for explicitly assigned projects. Every API and artifact request enforces access. Operator settings and credentials are inaccessible to clients.

Server-side browser execution is restricted to authorized staging targets with validation across redirects and network requests. Deny private, internal and metadata destinations by default. Credentials are encrypted at rest and excluded from evidence. Evidence is sanitized before sharing. The supported browser actions and site constraints are explicit. Scheduling and real notifications are future features until supported. Client release decisions remain manual.

For the first local slice, preserve the synthetic runner and add opt-in per-run client sharing with isolated access, without accepting external targets or credentials. This slice does not claim multi-project onboarding, owner setup, protected secrets, or journey authoring. Existing account authentication and operator allowlist remain local preview prerequisites.
