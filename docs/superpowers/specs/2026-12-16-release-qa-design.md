# Managed release QA
Agencies receive one local Slack payload per staging build with evidence. Clients decide on release. Synthetic login, booking and confirmation only. No production, external model, arbitrary tools or SaaS expansion.

## Approaches
Use the approved direct Playwright runner for control over assertions and retries. Extending the pytest summary plugin would also require adding triage and lifecycle management.
A bounded Python policy reads sanitized observations, compares against a passing baseline when available, retries one safe failure once and escalates uncertainty. Only first-pass success across all journeys is green.
