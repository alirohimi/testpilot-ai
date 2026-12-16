# Browser-first pilot implementation plan

1. Use existing synthetic-only runner as a bounded fixture. Add tests proving clients cannot access console APIs, unshared runs, settings or evidence, including guessed URLs and unrelated users.
2. Add an explicit operator approval of a completed synthetic run for a chosen existing account. Persist a revocable grant with the run. Return only approved synthetic report fields and allowlisted evidence to the recipient. Deny by default.
3. Add operator sharing controls and a client view at phone width. Test actual operator and client browser sessions, including revocation and reload.
4. Document preview setup and remaining work. Run targeted and regression tests. Later work must deliver one-time owner setup, real project membership, validated staging network boundaries, encrypted secrets, constrained journey builder, and safe client-ready authentication before real staging is enabled.
