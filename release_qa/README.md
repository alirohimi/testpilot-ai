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
