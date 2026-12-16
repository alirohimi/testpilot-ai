import json
import time
from types import SimpleNamespace
import pytest

from api.auth import get_current_user
from api.main import app


@pytest.mark.parametrize('failure', [False, True])
def test_omniflow_plan_approval_execution_and_project_publication(client, monkeypatch, tmp_path, failure):
    from api import qa_projects
    monkeypatch.setenv('RELEASE_QA_HOME', str(tmp_path))
    monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS', '1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        result = client.post('/release-qa/projects', json={'name':'Omni demo', 'mode':'omniflow_fixture'})
        assert result.status_code == 200
        base = '/release-qa/projects/' + result.json()['id']
        assert client.put(base+'/clients/2').status_code == 200
        proposal = client.post(base+'/agent-plan/propose', json={'brief':'omniflow synthetic', 'provider':'fixture'})
        assert proposal.status_code == 200
        suite = proposal.json()['suite']
        if failure:
            suite['journeys'][2]['steps'][-1]['value'] = '2 total'
            suite['journeys'][2]['safe_retry'] = True
        assert client.put(base+'/suite', json=suite).status_code == 200
        state = client.get(base+'/agent-plan').json()
        assert client.post(base+'/agent-plan/approve', json={'revision':state['revision']}).status_code == 200
        assert client.post(base+'/runs', json={'fake_transport':True, 'skip_network_gate':True}).status_code == 409
        def fake_suite(stage, journeys):
            assert journeys == suite['journeys']
            checks=[]
            attempts=[(journeys[0],1,True),(journeys[1],1,True),(journeys[2],1,not failure)]
            if failure: attempts.append((journeys[2],2,False))
            for index, (journey, attempt, passed) in enumerate(attempts):
                proof=f'{index}-flow.png'
                (stage/proof).write_bytes(b'\x89PNG\r\n\x1a\n')
                checks.append({'journey':journey['name'],'passed':passed,'attempt':attempt,'proof':proof,'elapsed_ms':1})
            (stage/'slack.json').write_text(json.dumps({'text':('REPRODUCIBLE FAILURE' if failure else 'PASS')+' · synthetic demo','checks':checks}))
        monkeypatch.setattr(qa_projects.omniflow_demo, 'boundary_verified', lambda: True)
        monkeypatch.setattr(qa_projects.omniflow_demo, 'run_suite', fake_suite)
        run = client.post(base+'/runs').json()['id']
        for _ in range(100):
            review=client.get(base+'/restricted-review/'+run)
            if review.status_code == 200: break
            time.sleep(.05)
        assert review.status_code == 200
        assert review.json()['journeys'][2]['outcome'] == ('REPRODUCIBLE_FAILURE' if failure else 'PASS')
        assert client.put(base+'/runs/'+run+'/approve').status_code == 409
        assert client.put(base+'/restricted-review/'+run).status_code == 200
        assert client.put(base+'/runs/'+run+'/approve').status_code == 200
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        result=client.get(base+'/restricted-results')
        assert result.status_code == 200 and result.json()[0]['journeys'][2]['attempts'] == (2 if failure else 1)
        assert 'Synthetic Cafe' not in result.text and 'proof' not in result.text
        assert client.get(base+'/runs/'+run+'/evidence/0-flow.png').status_code == 404
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=3)
        assert client.get(base+'/restricted-results').status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user,None)
