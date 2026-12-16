# Release QA implementation plan
1. Exercise api/main.py through a fake completion client in tests/test_model_boundary.py. Confirm leaked synthetic email, then pass scrubbed input and rerun.
2. Write tests/test_release_qa.py for deploy success, intermittent, repeat, blocked, missing evidence and duplicates. Confirm missing runner. Implement release_qa with fixed local demo, Chromium and persisted per-build report.
3. Wire successful demo deployment to QA in .github/workflows/release-qa.yml, document run commands and inspect a fresh local report. Run pytest and check diff.
