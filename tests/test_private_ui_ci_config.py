from pathlib import Path
import yaml


def test_private_ui_ci_is_scoped_offline_and_uses_restricted_synthetic_reports():
    root = Path(__file__).resolve().parents[1]
    path = root / '.github/workflows/omniflow-private-ui-ci.yml'
    assert path.is_file()
    text = path.read_text()
    workflow = yaml.safe_load(text)
    assert workflow['permissions'] == {'contents':'read'}
    assert 'codex/omniflow-ui-qa' in text
    assert 'persist-credentials: false' in text
    assert 'f39bd174c80c27d46e6905a50ed442d11470cec7' in text
    assert 'verify_omniflow_ci_boundary.py' in text
    assert '--network none' in text and '--cap-drop ALL' in text
    assert '--read-only' in text and 'no-new-privileges' in text
    assert '/app/private_ui_rehearsal.py' in text
    assert 'synthetic-ui-reports.json' in text and 'retention-days: 1' in text
    assert 'secrets.' not in text and 'GROQ_API_KEY' not in text and 'push: true' not in text


def test_ci_report_validator_accepts_only_three_restricted_reports(tmp_path):
    import json
    import os
    import subprocess
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load((root/'.github/workflows/omniflow-private-ui-ci.yml').read_text())
    steps = workflow['jobs']['ui-rehearsal']['steps']
    run = next(step['run'] for step in steps if step.get('name') == 'Validate restricted synthetic reports')
    names = [['Temporary session gate','Start session','Empty activity'],
             ['Start session','Add expense','Check activity'], ['Start session','Add expense','Check activity']]
    reports=[]
    for index in range(3):
        rows=[{'name':name,'outcome':'PASS','reason':'ASSERTIONS_PASSED','attempts':1,'elapsed_ms':1} for name in names[index]]
        if index == 2:
            rows[-1].update(outcome='REPRODUCIBLE_FAILURE',reason='ASSERTION_FAILED_TWICE',attempts=2)
        reports.append({'build_id':str(index)*32,'journeys':rows})
    log=tmp_path/'ui-rehearsal.log'
    def write(): log.write_text('\n'.join('Run triggered via authenticated local API with UI browser closed\nPublished synthetic client report: '+json.dumps(row) for row in reports))
    write()
    env={**os.environ,'RUNNER_TEMP':str(tmp_path)}
    result=subprocess.run(['bash','-c',run],env=env,capture_output=True,text=True,timeout=10)
    assert result.returncode == 0
    assert json.loads((tmp_path/'synthetic-ui-reports.json').read_text()) == {'run_trigger':'authenticated_local_api_ui_closed','reports':reports}
    reports[0]['journeys'][0]['raw_error']='dummy-private'
    write()
    assert subprocess.run(['bash','-c',run],env=env,capture_output=True,text=True,timeout=10).returncode != 0
