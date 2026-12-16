"""Exercise the installed pytest entry point against synthetic failures."""
import os
import subprocess
import sys


def test_installed_plugin_triages_failure(tmp_path):
    env = dict(os.environ)
    env.pop("PYTEST_DISABLE_PLUGIN_AUTOLOAD", None)
    env["PYTHONPATH"] = os.environ.get("TESTPILOT_INSTALLED_PATH", "")
    sample = tmp_path / "test_sample.py"
    sample.write_text("def test_failure():\n    raise TimeoutError('synthetic timeout password=fake-secret-123')\n")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--testpilot", "--tb=no", str(sample)],
        cwd=tmp_path, env=env, text=True, capture_output=True,
    )
    assert result.returncode == 1, result.stdout + result.stderr
    assert "TestPilot AI triage" in result.stdout
    assert "timeout" in result.stdout.lower()
    assert "fake-secret-123" not in result.stdout
