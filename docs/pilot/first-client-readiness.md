# First client release QA readiness

## Offer

Operate one explicitly authorized staging application and three agreed functional journeys. Run manually against a specific staging build, review the assertions and evidence, and deliver a report through a customer-approved channel. The customer decides whether to release. Agree on the scope, test accounts, synthetic data, safe retry rules and delivery expectations before the pilot.

## Current rehearsal

The project console can save and run a suite of exactly three ordered, visually authored journeys against either of two bundled, offline synthetic pages. Each attempt starts a fresh browser context. A single failed journey marked safe to retry can be retried once, with the first and second evidence retained. It can show assertions and screenshots and let an operator approve a result for project members. Unapproved results and evidence are denied to clients, and project access is enforced by the server. A completed report requires referenced PNG evidence before approval.

The separate bundled three-check runner exercises a normal pass, a reproducible failure, an intermittent retry-pass, missing evidence and a blocked case. Its retry is limited to one for a synthetic check. The visual suite reuses the existing fixture worker and reports a pass, intermittent result, reproducible failure, needs-review or blocked outcome. The older fixed demo runner remains available for existing projects.

Both runners intercept network requests and use owned bundled fixtures, with a bounded worker process. This proves fixture isolation only. It does not prove network isolation for real sites. The visual-flow screenshots mask input and textarea elements, but cannot guarantee removal of secrets or personal data displayed elsewhere. Use synthetic inputs only. The fixture report adapter writes a local simulated Slack payload. It sends nothing to Slack.

## Local report delivery rehearsal

1. Run the bundled demo with normal and failure scenarios. Inspect the assertions and screenshots, including the status of a repeated check.
2. Inspect the local simulated Slack report. Check that it identifies the build, verdict, expected and observed values, evidence and the customer's release decision.
3. Review every artifact for data exposure. Approve a project result only when its evidence is present and appropriate. Verify the assigned client sees it and another client cannot fetch it or its evidence directly.
4. Draft a concise report for a customer-approved delivery channel. This is a local rehearsal. Do not send the report or screenshots externally during the rehearsal.

## Gates before a paying pilot

- A clean, persistent, access-controlled instance with backup and recovery tested. The Railway demo is synthetic and separate.
- Disposition of the previously committed database credential and all affected installations. The identified Supabase project is inactive. It has not been restored or rotated by this work.
- Explicit written authorization for one staging HTTPS origin, paths, three journeys, test account and dummy data. No production target.
- Server-side target validation and enforcement at connection time for redirects, DNS and subresources. Reject private, internal and metadata destinations by default. Verify runner isolation and resource budgets independently.
- Scoped test-account credentials held server-side, never returned to browser clients, logs, reports or evidence. Test rotation and revocation. Secret references are not supported yet.
- Revalidate the three authored journeys, bounded report and per-journey safe-retry decision against the authorized staging system once its controls are implemented. A retry-pass must remain intermittent rather than green.
- Review evidence redaction, screenshots and model boundaries with synthetic secrets and relevant negative cases. Pattern redaction alone is insufficient. No external model receives customer artifacts until explicitly approved and reviewed.
- Verify direct report and artifact access across projects, approval rules, auditability and deletion or retention agreed with the client.
- A customer-approved delivery channel and manual review process. Real Slack delivery is not implemented.
- Focused security review of authorization, network isolation, credential storage and artifacts before handling client data.

## Proposed staging controls

An operator records one explicitly authorized HTTPS origin and allowed paths per project. A separate isolated worker enforces the target at DNS resolution and connection time and blocks unapproved redirects and subresources, private, loopback, link-local and metadata destinations. Network isolation must apply outside browser routing as well. A secret manager holds scoped test credentials, and the browser receives them only inside the worker. Screenshots and reports must exclude sensitive values before client publication. Validate these boundaries with controlled local fixtures and a focused security review before enabling the staging switch. No real target is connected by this implementation.

## Staging safety foundation

`release_qa.staging_safety` contains a standalone loopback-only fixture checker and a disabled real-worker contract. The fixture checker returns only a fixed step label and HTTP outcome. It does not run browser actions or inspect response bodies, so a successful fixture check is not a release verdict. It is not connected to the project API or the UI. Its direct origin and path checks are application-level controls, not an operating-system egress policy.

The local two-server tests exercise an unapproved port, redirect, page containing a subresource, URL variants and a generated dummy credential. The real-worker contract returns blocked before resolving a secret or opening a socket. No actual secret storage, browser worker, sanitized real-site evidence pipeline or independent network sandbox exists yet.

For staging readiness, build a separately deployed worker whose only egress passes through a default-deny network enforcement point outside Chromium. Pin and revalidate resolved addresses at connection time, deny internal and metadata addresses, and apply approved origin and path policy to redirects and every subresource. The worker must not have a bypass path to DNS or direct outbound sockets. Verify the deployment boundary independently, including DNS changes and connection reuse. No raw DOM, logs, traces, screenshots from credential or private-data pages, or external-model forwarding should be enabled by default. Start with fixed status and step labels. Add project-scoped secret references through a real secret provider only after access, lifecycle and leak tests pass. Preserve operator-only review and project-scoped approved publication.

## Restricted client projection and packaged rehearsal

`python -m release_qa.rehearsal` runs three bundled synthetic journeys offline and projects a simulated reviewed report. Install the package and browser dependencies in an isolated test environment first. The rehearsal creates generated dummy data and uses temporary local artifacts. It does not send a report or access real staging. The resulting client schema contains the approved build identifier and approved journey names, fixed outcome and reason values, attempt counts and elapsed milliseconds.

`release_qa.client_projection` is connected to the restricted fixture publication API. It is not itself an authorization mechanism. The API supplies the project-scoped approved plan and reviewed run from server-owned storage. Its approval flag must never be taken directly from a client request. The projection constructs output fields explicitly and rejects mismatched, incomplete, duplicate or unapproved run records. It can reject supplied known secret values in approved labels, but cannot identify every secret or personal value. Approved build identifiers and journey labels must themselves be reviewed and constrained. The restricted fixture API binds the plan revision, run and review to project authorization. Before real use, independently verify the publication endpoint, persistent storage and all alternate artifact routes. The existing fixture demo remains a separate screenshot-capable path.

## Independent hosting acceptance

A separate worker deployment must enforce default-deny network policy outside the browser. Its only approved outbound route should be through a separately controlled policy enforcement point. That point must validate the approved HTTPS origin and paths, resolve and pin approved public addresses at connection time, reject private, loopback, link-local and metadata destinations, and reapply policy to redirects and subresources. DNS, direct sockets, alternate protocols, proxy bypass, connection reuse and IPv6 require explicit coverage. Deny on policy or resolver errors. No free-form browser scripting or navigation should be accepted.

Before enabling staging, an independent reviewer should exercise the deployed boundary with owned fixture services. They should observe allowed requests arriving only at the authorized fixture, blocked requests never reaching an unapproved fixture, blocked cross-origin redirects and subresources, rejection of disallowed DNS answers and connection-time changes, and no direct egress when the proxy is stopped. Test the same controls from inside the worker network namespace with logs that contain no secrets. Verify process, time and resource limits and that credentials cannot leave their project scope.

The worker must default to fixed-schema outcomes only, with no raw DOM, logs, traces, private-page screenshots or external-model forwarding. Independently test direct API and artifact URLs across tenants before and after approval. The current environment cannot create the required network namespace because its user-ID map is read-only, so none of these deployment guarantees has been established here.

Owner decisions still needed include the persistent host and its network enforcement, credential store and rotation responsibility, the disposition of the previously exposed credential, an explicitly authorized staging target and synthetic test account, three agreed journeys and retry permissions, and the customer's report delivery channel. Keep staging disabled until the technical acceptance tests and focused security review pass.

## Connected restricted fixture publication

The project API supports an explicit `restricted_fixture` mode for local rehearsal. An operator saves an approved three-journey suite, runs the existing offline fixture worker, views the restricted projection, records review, then approves the unchanged projection for publication. Server-owned SQLite records bind the project, suite revision and run snapshot. A changed suite makes old runs stale and removes their restricted results from the current client view. Restricted mode requires one final assertion per distinct named journey. The separate demo mode retains its synthetic screenshots.

For restricted projects, the existing raw results and evidence routes return not found. Clients can access only their own project's approved fixed-schema results. The existing console can create a restricted synthetic rehearsal project, run its three journeys, display an operator-only restricted preview, record review, and publish the approved summary. Assigned clients see a read-only summary without screenshots. The view refreshes and clears a report when its suite becomes stale or access fails. Stale and blocked runs are explained to the operator. Its synthetic build ID is the server-generated run ID, not a staging deployment identifier. Real staging remains disabled. Review and publication checks are exercised with generated dummy fixture values and two projects. Unknown report fields and screenshots are not copied into published data. Published output is stored at approval, so later modifications to the fixture report do not alter it.

This remains a rehearsal boundary. Project names, build labels and approved journey names still require operator review, and checking known fixture values cannot guarantee detection of unknown sensitive information. A production worker, tamper-resistant persistent storage, scoped credential provider, independent network enforcement and security review remain outstanding. The exposed historical credential has not been rotated. A real customer has not authorized a target or delivery channel.

## Agentic synthetic proof

Restricted demo projects can choose one of two named synthetic booking briefs. The local fixture planner produces different constrained plans for form checks and submission checks. Unsupported free-form briefs are rejected. Operators must review all three journeys and assertions, edit as needed, save, and explicitly approve that exact revision. Editing or reproposing invalidates approval. The deterministic compiler emits three inspectable Playwright scripts, but does not execute those generated files. The existing bounded offline fixture runner executes the same validated and approved structured plan, and the existing restricted publication path exposes reviewed summary fields only.

This proves an approval and compilation workflow for two fixed fixture briefs. An optional OpenAI adapter exists, but is disabled by default and has only been tested with a fake client. It sends only fixed synthetic catalog text and accepts responses only when actions, targets, order and assertions satisfy the selected fixture contract. It is not verified production AI planning, autonomous investigation, execution of generated scripts, or real staging support. A real model, trusted target and network isolation, credential management, sanitization and independent security review remain separate prerequisites.

## OmniFlow local candidate and release-report checklist

The offline bundled browser fixture has a loopback canary test covering a page's image and fetch requests; the separate canary service receives neither. This verifies those fixture-browser cases only, not an OS-level network boundary. Direct `unshare` and `bwrap` fail while setting the read-only user-ID map. A separate Docker scaffold with `network_mode: none` did provide a loopback-only namespace and blocked a controlled host canary. The final OmniFlow image remains unbuilt and its actual boundary and execution are not verified; do not substitute browser interception for the independent boundary. See `docs/pilot/omniflow-offline-container.md`.

The disposable checkout at `alirohimi/omniflow-web` commit `f39bd174c80c27d46e6905a50ed442d11470cec7` offers a local temporary session when cloud configuration is absent. A standalone local browser rehearsal started that session, created a dummy expense and checked it in Activity. It verified the temporary session cleared on reload. Browser routing allowed the local development origin only and rejected other requests. This is a sequential smoke check, not three independent TestPilot journeys or proof of operating-system-level network isolation. It did not use production services or real data.

- [x] Identify a disposable local candidate and pin its source commit.
- [x] Start a temporary session using a clean browser context and synthetic data.
- [x] Add a dummy expense and confirm it appears in Activity.
- [x] Produce a local, unreviewed dummy report with the observed checks. No report was sent or published.
- [ ] Independently verify a separate browser worker with default-deny egress outside the browser, including DNS, redirects and subresources. The current environment cannot establish this boundary.
- [ ] Add an operator-approved target and paths, scoped encrypted credentials or secret references, and an appropriate durable host. Keep production and real customer data out until those controls and independent review pass.
- [ ] Verify the fixed OmniFlow adapter and approved plan against the actual packaged app. The API and browser-action adapter are connected in source and contract-tested with fakes; the full image has not been built or run.
- [ ] Demonstrate three independently resettable OmniFlow journeys through TestPilot, including an ordinary functional failure and explicit safe-retry behavior.
- [ ] Bind the actual reviewed deployment/build identifier, review evidence with the operator and publish only the allowed client projection for the correct project.
- [ ] Obtain a customer-approved delivery channel and review the previously exposed credential disposition.

Real model validation requires a separate authorization for provider usage and potential cost, a server-side API key, and an explicitly configured model and enable flag. No live model call has been made. The inactive Supabase project remains untouched.
