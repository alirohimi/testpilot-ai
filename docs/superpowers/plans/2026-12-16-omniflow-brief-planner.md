# OmniFlow Brief Planner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A plain-language brief in the existing operator UI produces a relevant, editable OmniFlow test plan; after approval TestPilot executes exactly that plan on the fixed offline demo and publishes a reviewed, project-scoped client report.

**Architecture:** Reuse the existing catalog/contract planner (`release_qa/brief_planner.py`), suite schema (exactly 3 journeys), approval/revision flow, structured runner, and restricted reporting. Add two OmniFlow contracts built from allowlisted journey templates in `release_qa/omniflow_demo.py`, and route the OmniFlow propose endpoint through the existing planner adapters (fixture or gated OpenAI) instead of the single fixed brief.

**Tech Stack:** Python 3.13, FastAPI, Playwright 1.66 (bundled Chromium 160), pytest.

**Spec:** User task 2026-12-16 (two dummy briefs A/B below). Baseline `e823db6`, green run 49823007358 — do not redo the Chromium fix.

## Global Constraints

- Runtime stays network-disabled, non-privileged, read-only; fixed target `http://127.0.0.1:4173`; isolation gate unchanged.
- Never execute arbitrary generated code; runner interprets approved structured steps only.
- Never silently fall back to fixed cases on provider failure; never weaken assertions.
- Original brief text is not sent to a provider in the API path; only the catalog key is sent, per existing `brief_planner` design. (The separate smoke script sends only the two sanitized dummy briefs + action catalog, and only when explicitly enabled.)
- No real provider call, push, merge, or deploy in this task. Show diff before pushing.

## Review Focus

- Brief A ("Verify I can start a temporary session.") must produce a plan with no expense fill/save steps.
- Brief B ("Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.") must assert the specific merchant (`Synthetic Cafe`) in Activity — not merely opening Activity or a count.
- Unsupported targets/briefs, unsupported amounts/merchants, missing/extra steps, weakened assertions, and malformed/duplicate-key provider JSON must be rejected; provider exceptions surface as actionable 503s without leaking provider text.
- Stale approvals must stay rejected: editing the saved suite after approval invalidates execution (existing revision flow); `validate_plan` must reject non-template edits.
- Legacy `omniflow synthetic` rehearsal contract (`1 total`, intentional `2 total` + retry) must keep working unchanged.

---

### Task 1: Allowlisted OmniFlow journey templates + specific assertions

**Files:**
- Modify: `release_qa/omniflow_demo.py`
- Test: `tests/test_omniflow_adapter.py`

**Interfaces:**
- Produces: `temporary_session_plan()`, `expense_activity_plan()` (3 journeys each, `safe_retry=False`), template-based `validate_plan(plan)`, `perform_step` verify values `Start a temporary session`, `0 total`, `Synthetic Cafe` (exact).
- Preserves: `demo_plan()` output byte-identical.

- [ ] Step 1: Write failing tests — new contracts validate; `perform_step` accepts new verify values; gate/empty-activity/merchant templates pass with real page fakes; mixed/non-template steps, missing verify, extra steps rejected; legacy `demo_plan()` and `2 total` variant still validate.
- [ ] Step 2: Run `pytest tests/test_omniflow_adapter.py -v` — expect FAIL (functions/values missing).
- [ ] Step 3: Implement journey template constants in `omniflow_demo.py`; refactor `demo_plan()` onto them; add the three verify values to `perform_step` (exact set); rewrite `validate_plan` to template-match steps (3 journeys, distinct names, bool `safe_retry`, `2 total`→`1 total` normalization) and return a deepcopy.
- [ ] Step 4: Run adapter tests — expect PASS.

### Task 2: Brief catalog intent + OmniFlow contracts in the planner

**Files:**
- Modify: `release_qa/brief_planner.py`
- Test: `tests/test_brief_planner.py`

**Interfaces:**
- Consumes: Task 1 contract builders.
- Produces: catalog keys `omniflow synthetic`, `omniflow temporary session`, `omniflow expense in activity`; intent-based `canonical_brief` for OmniFlow briefs (temporary-session intent without expense → session key; expense+activity intent → expense key; amounts/merchants other than MYR 12.50 / Synthetic Cafe rejected); `fixture_contract` dispatch for the new keys. Existing booking keys unchanged.

- [ ] Step 1: Write failing tests — briefs A and B (and phrasing variants) map to the right contracts; A plan contains no fill/Save steps; B last verify is `Synthetic Cafe`; unsupported amount/merchant/brief rejected before provider; mocked provider weakening B's assertion to `1 total` rejected; provider exception → `Planner unavailable`.
- [ ] Step 2: Run `pytest tests/test_brief_planner.py -v` — expect FAIL.
- [ ] Step 3: Implement intent rules + contract dispatch in `brief_planner.py` (no other `plan_brief` changes).
- [ ] Step 4: Run planner tests — expect PASS.

### Task 3: API propose path + operator UI brief options

**Files:**
- Modify: `api/qa_projects.py` (propose endpoint: OmniFlow uses `planner_for` + `plan_brief`), `web/ui/qa-projects.html` (OmniFlow brief `<select>` gains A and B options, legacy kept)
- Test: `tests/test_brief_api.py`, `tests/test_omniflow_api.py`

**Interfaces:**
- Consumes: Task 2 `plan_brief`/`Planner` behavior and endpoint error mapping (422 unsupported, 503 unavailable/rejected, 403 real-planner disabled).
- Produces: `POST /agent-plan/propose` with brief A/B + `fixture` or gated `openai` returns the brief's contract suite; existing approve/run/report flow unchanged.

- [ ] Step 1: Write failing API tests — propose A returns session plan (no expense steps), save+approve works, stale revision rejected; propose B returns merchant-activity plan; unsupported brief 422; openai without enable flag 403; legacy `omniflow synthetic` still returns `demo_plan()`.
- [ ] Step 2: Run API tests — expect FAIL.
- [ ] Step 3: Implement endpoint routing + UI options (smallest edits).
- [ ] Step 4: Run API tests — expect PASS.

### Task 4: Gated real-model smoke script (not run)

**Files:**
- Create: `scripts/omniflow_planner_smoke.py`
- Test: `tests/test_omniflow_planner_smoke.py`

**Interfaces:**
- Produces: script that requires `TESTPILOT_ENABLE_REAL_PLANNER=1`, model env, and API key; otherwise exits nonzero with a clear message and makes no network call. When enabled, sends only briefs A/B + the allowlisted action catalog, validates responses with `validate_plan` + relevance checks (A: no expense steps; B: final verify `Synthetic Cafe`), prints plan summaries without secrets.

- [ ] Step 1: Write failing test — subprocess run without env exits nonzero, prints enablement message, no provider constructed (assert by absence of network/model output; script must fail before importing/calling a client).
- [ ] Step 2: Run test — expect FAIL (script missing).
- [ ] Step 3: Implement script.
- [ ] Step 4: Run test — expect PASS. Do not run the smoke script against a real provider.

### Task 5: End-to-end verification (mock + actual browser)

**Files:** none (verification only)

- [ ] Step 1: Run targeted tests (adapter, planner, brief API, OmniFlow API/runtime/CI/entrypoint).
- [ ] Step 2: Run actual offline browser flow on host against the real pinned dist for Plan A and Plan B contracts via `_worker` (matched bundled Chromium): A passes with no expense added; B passes with merchant assertion; intentional-failure variant still reproducible.
- [ ] Step 3: Run full `pytest tests/`; report baseline failures by name (10 pre-existing macOS `/usr/bin/chromium` browser tests).
- [ ] Step 4: Show final diff; no push without approval.
