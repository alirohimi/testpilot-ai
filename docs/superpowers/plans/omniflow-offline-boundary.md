# Offline OmniFlow rehearsal boundary

**Goal:** Prepare a closed local rehearsal without enabling unverified OmniFlow execution.

**Architecture:** A fixed synthetic catalog describes two briefs and three resettable journeys in the existing step vocabulary. A single network-disabled, unprivileged container entrypoint refuses to run until execution and reviewed publication are connected and independently verified. No arbitrary targets, secrets or external services are accepted.

**Tasks:** Test the catalog and exact validation first, then implement it; validate the container configuration and blocked entrypoint. Separately connect the approved TestPilot plan, OmniFlow interpreter and reviewed publication on a host that can run the complete isolation acceptance test. Never treat configuration inspection as proof of isolation or an unexecuted report as a release verdict.
