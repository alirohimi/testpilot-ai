import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'omniflow_planner_smoke.py'


def _run(extra_env):
    env = {k: v for k, v in os.environ.items()
           if k not in ('TESTPILOT_ENABLE_REAL_PLANNER', 'TESTPILOT_PLANNER_MODEL', 'OPENAI_API_KEY')}
    env.update(extra_env)
    return subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=15, env=env)


def test_smoke_script_fails_closed_without_explicit_enablement():
    result = _run({})
    assert result.returncode != 0
    assert 'not run' in (result.stdout + result.stderr)
    assert 'Smoke PASS' not in (result.stdout + result.stderr)


def test_smoke_script_fails_closed_without_model_or_key():
    result = _run({'TESTPILOT_ENABLE_REAL_PLANNER': '1'})
    assert result.returncode != 0
    assert 'not run' in (result.stdout + result.stderr)
    assert 'Smoke PASS' not in (result.stdout + result.stderr)
