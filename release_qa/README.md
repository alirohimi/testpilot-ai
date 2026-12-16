# Managed release QA demo

From the repository root on Linux with Python 3.13 and a virtual environment:

```sh
python -m pip install -e '.[test]' -r release_qa/requirements.txt
python -m playwright install --with-deps chromium
TESTING=1 python -m pytest tests/test_release_qa.py tests/test_model_boundary.py
python -m release_qa build01 --deploy-only
python -m release_qa build01 --check-only
python -m release_qa build02 --scenario intermittent
python -m release_qa build03 --scenario repeat
```

The offline deploy copies a bundled synthetic app to qa-results/BUILD and writes
a readiness marker. The browser accepts only the bundled bytes at a fixed
intercepted demo address. No URL argument, client credentials or network
service is required. A system chromium executable takes precedence over the
Playwright browser. The agent uses a fixed Python policy without model calls.
A fresh page replays prerequisites for each journey. Each assertion checks the
visible output immediately after a synchronous demo interaction.

Read qa-results/BUILD/slack.json alongside the numbered PNG files. The text
field is the simulated Slack message. Checks include expected and observed
values and TestPilot triage on mismatches. PASS requires three initial matches.
One known failure gets a single replay. Recovery is INTERMITTENT and the same
mismatch twice is REPRODUCIBLE FAILURE. Missing evidence (scenario missing)
or inconsistent results need review. An unavailable browser or demo
(scenario blocked) or the 30 second worker limit yields BLOCKED. The report
is advisory. A successful process exit only means the report is available.

Use a new build ID for each deployment. The first scenario and completed report
are retained under a per-build file lock. The latest passing comparison is
local to the results directory. The main-branch workflow stages the offline
app on its runner, checks it after deployment succeeds and retains local
adapter output and screenshots as CI artifacts. It uses SHA concurrency and
Actions cache for reuse across ephemeral runners. Eviction can cause a recheck
or loss of the previous baseline. A durable shared ledger would be needed for
stronger cross-run guarantees. No real Slack, production or release action is
configured. Do not use real logs or customer data in this demo.

## Operator console

Install the Playwright dependency above and run the FastAPI app locally. Set
`RELEASE_QA_OPERATOR_IDS` to a comma-separated list of existing TestPilot user
IDs. The list is empty by default and all users are denied console access until
explicitly added. Keep this server-side setting under administrator control.
Set `RELEASE_QA_HOME` to a private, persistent directory outside the web root.
For example, with an existing user ID 1 and a local database:

```sh
export RELEASE_QA_OPERATOR_IDS=1
export RELEASE_QA_HOME="$PWD/qa-console-data"
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Sign into TestPilot and open `/testpilot-ai/release-qa.html`. Each allowed user
has separate configuration and run evidence. The configured project name is a
label and the journeys are fixed for the bundled synthetic demo. The scenario
and retry limit affect the next run. Slack reports are simulated. Server
process restarts interrupt active runs. Preserve the database and console data
on persistent storage if history is needed after a restart.

### Local synthetic client preview

The operator can open a completed synthetic run, enter an existing account ID,
and select **Share this result**. The recipient signs in and opens
`/testpilot-ai/client-results.html`. Access is granted for that individual run
only. An operator can revoke access using the same account ID in the run view.
The sharing flow accepts the bundled demo only. Do not use real staging data
or credentials with this prototype.

This preview still requires server setup and an operator ID allowlist. Owner
setup, project membership and invitations, a journey builder, protected test
credentials, safe external target validation, and client-ready session security
are not implemented. The current account system has not been hardened for a
public client deployment. Do not expose this preview publicly.

### Synthetic project preview

Open `/testpilot-ai/qa-projects.html` after signing in as an allowed operator.
Create a project, choose the order of the three predefined checks and the demo
booking time, validate and save, add an existing client account ID, then run.
Approve a completed result before clients can see it. Project clients open the
same page to view approved results and screenshots. Removing a client removes
access to project results and evidence. Project membership and result approval
are stored in the private console data directory.

This remains a synthetic-only preview. It does not create invitations, support
arbitrary step authoring, configure staging targets, or store real credentials.
For a local-only installation without an existing operator allowlist, a signed-in
user can claim the owner role once through the project page. Bind directly to
loopback, with no reverse proxy, when using this setup. The owner can generate
one-time operator invitations and operators can generate client invitations.
Account verification and authentication need hardening before client deployment.


The visual flow editor supports ordered open, fill, click and verify steps for
the bundled booking and support fixtures. It uses accessible labels and button
names. Only `/booking` and `/support` are available. Validation checks the
structure before saving. Element availability is checked during a run. Use
synthetic values only. Input fields are masked in saved screenshots.
