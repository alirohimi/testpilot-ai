import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_rehearsal_entrypoint_fails_closed_without_approved_integration():
    script = ROOT / 'scripts' / 'omniflow_container_rehearsal.py'
    assert script.is_file(), 'Offline rehearsal entrypoint is missing'
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=5)
    assert result.returncode != 0
    assert 'BLOCKED' in result.stdout
    assert 'not connected' in result.stdout


def test_compose_never_exposes_network_or_host_data():
    path = ROOT / 'compose.omniflow-rehearsal.yml'
    assert path.is_file(), 'Isolated rehearsal configuration is missing'
    result = subprocess.run(['docker', 'compose', '-f', str(path), 'config', '--format', 'json'], capture_output=True, text=True, timeout=10, check=True)
    config = json.loads(result.stdout)
    assert set(config['services']) == {'rehearsal'}
    service = config['services']['rehearsal']
    assert service['network_mode'] == 'none'
    assert service.get('ports', []) == []
    assert service.get('volumes', []) == []
    assert service.get('privileged', False) is False
    assert service['read_only'] is True
    assert 'ALL' in service['cap_drop']
    assert 'no-new-privileges:true' in service['security_opt']


def test_rehearsal_image_installs_driver_matched_browser():
    dockerfile = (ROOT / 'Dockerfile.omniflow-rehearsal').read_text()
    assert 'PLAYWRIGHT_BROWSERS_PATH=/ms-playwright' in dockerfile
    assert 'python -m playwright install --only-shell chromium' in dockerfile
    assert 'USER 65534:65534' in dockerfile
    entrypoint = (ROOT / 'scripts/omniflow_container_rehearsal.py').read_text()
    assert "'PLAYWRIGHT_BROWSERS_PATH':os.environ.get('PLAYWRIGHT_BROWSERS_PATH', '/ms-playwright')" in entrypoint


def test_rehearsal_build_context_is_allowlisted_for_demo_and_runtime():
    ignore = ROOT / 'Dockerfile.omniflow-rehearsal.dockerignore'
    assert ignore.is_file(), 'Dedicated allowlisted build context is missing'
    rules = ignore.read_text().splitlines()
    assert rules[0] == '*'
    assert '!build/omniflow-synthetic-dist/**' in rules
    assert '!release_qa/*.py' in rules
    assert '!api/*.py' in rules
    assert '!scripts/omniflow_container_rehearsal.py' in rules
    assert not any(rule.startswith('!.env') for rule in rules)
    assert 'COPY --chmod=0444 scripts/omniflow_container_rehearsal.py' in (ROOT / 'Dockerfile.omniflow-rehearsal').read_text()
    assert 'COPY --chmod=0555 build/omniflow-synthetic-dist/' in (ROOT / 'Dockerfile.omniflow-rehearsal').read_text()
