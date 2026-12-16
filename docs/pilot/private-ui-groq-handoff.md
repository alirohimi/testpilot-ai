# Private synthetic UI rehearsal and Groq handoff

The private UI rehearsal is a local candidate, not a deployed service. It uses the pinned public OmniFlow dummy app, fixed local loopback targets, the existing network-isolation preflight, synthetic accounts, and the TestPilot operator and read-only client UI. The harness asks an operator to type `APPROVE` after each of three plans and each of three restricted reports. It checks the two distinct fixed brief contracts, a deliberate ordinary assertion failure with one safe retry, stale and unapproved plans, and project isolation. It does not execute generated scripts or call a model. The actual container path still needs a fresh real-browser run on a host with enough disk and independently verified network isolation.

From this worktree on such a host, after preparing the pinned clean checkout and its local Vite dependencies:

```sh
python scripts/prepare_omniflow_dist.py /path/to/omniflow-checkout
docker compose -f compose.omniflow-rehearsal.yml build
docker compose -f compose.omniflow-rehearsal.yml run --rm --no-deps --entrypoint python rehearsal /app/private_ui_rehearsal.py
```

Do not add network access, host mounts or capabilities. Independently verify the actual container's loopback-only boundary and controlled host canary before trusting results. The bundled local planner remains the default; these two fixed contracts are a simulation, not general agentic planning.

The proposed `codex/omniflow-ui-qa` branch has a separate, branch-scoped CI workflow prepared in `.github/workflows/omniflow-private-ui-ci.yml`. If later approved and pushed, it builds the pinned public demo, verifies a controlled host canary, and runs the private UI rehearsal with networking disabled. CI supplies synthetic approval inputs; this is an automated rehearsal, not a human client approval. It validates and retains only three fixed-schema synthetic reports for one day. It sends no Groq request or secret and does not deploy. The workflow has not been run at this revision. The existing `codex/omniflow-offline-ci` workflow covers the older fixed-plan run, not this UI A/B sequence.

## Groq configuration

Groq is separately opt-in for the server-side synthetic planner. It uses the fixed official endpoint `https://api.groq.com/openai/v1`, fixed model `openai/gpt-oss-20b`, a separate `GROQ_API_KEY`, zero SDK retries, and no fallback. Only canonical synthetic fixture descriptions and contracts are sent. The browser never receives the key. The no-network rehearsal intentionally does not pass a key or enable Groq.

For a future separately authorized local validation on macOS, create a **generic password** named `TestPilot-Groq` for your macOS account in Keychain Access, then launch the local server from a shell with:

```sh
export TESTPILOT_ENABLE_GROQ_PLANNER=1
export GROQ_API_KEY="$(security find-generic-password -a "$USER" -s TestPilot-Groq -w)"
# Start the local TestPilot server from this shell.
```

The command does not put the key itself in shell history or source files; the server process receives it in its environment. Do not print the variable, put it in browser storage, commit it, or use it in the offline container. The actual Groq account, key, model availability, rate limits, and any provider charges have not been checked. No live call was made here. A disabled flag, missing key, provider error or malformed response blocks the proposal and invalidates the previous approval.

The three pending OpenCode files were not changed. To integrate their local smoke command, use the shared factory instead of constructing an SDK client independently:

```python
from release_qa.provider_config import build_planner
from release_qa.brief_planner import plan_brief

plan = plan_brief(approved_synthetic_brief, build_planner("groq"))
```

Keep provider choice explicit, catch configuration and planning errors without printing their underlying messages, and keep the fixture default. The factory fixes the endpoint and model; it accepts no model or endpoint arguments. Do not merge or overwrite the pending local edits without reviewing them.

After reviewing and integrating the Mac edits so that the smoke command explicitly selects `build_planner("groq")`, configure the two variables above and run:

```sh
python scripts/omniflow_planner_smoke.py
unset GROQ_API_KEY TESTPILOT_ENABLE_GROQ_PLANNER
```

Inspect the pending script first: the committed baseline still uses its older OpenAI configuration and does not yet select the shared Groq factory. The command above is a future live provider call after that integration, not a verification performed here. Check the account's free-tier terms and model availability before running it.
