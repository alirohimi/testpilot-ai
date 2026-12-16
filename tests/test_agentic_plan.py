import time
import copy
import ast
from types import SimpleNamespace
from api.auth import get_current_user
from api.main import app


def test_simulated_plan_requires_revision_approval_and_drives_fixture_run(client, monkeypatch, tmp_path):
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path));monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Agent demo','mode':'restricted_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        proposal=client.post(base+'/agent-plan/propose',json={'brief':'Check booking flow'}).json()
        assert proposal['planner']=='simulated'
        assert 'selected synthetic brief' in proposal['message']
        assert len(proposal['suite']['journeys'])==3
        assert proposal['suite']['journeys'][1]['steps'][-1]['value'] == 'Name entered'
        assert client.post(base+'/runs').status_code==409
        suite=proposal['suite']
        assert client.put(base+'/suite',json=suite).status_code==200
        state=client.get(base+'/agent-plan').json()
        assert state['approved'] is False
        assert client.post(base+'/agent-plan/approve',json={'revision':state['revision']-1}).status_code==409
        response=client.post(base+'/agent-plan/approve',json={'revision':state['revision']})
        assert response.status_code==200
        assert len(response.json()['scripts'])==3
        assert all('expect(' in script['content'] for script in response.json()['scripts'])
        assert all(ast.parse(script['content']) for script in response.json()['scripts'])
        assert client.get(base+'/agent-plan').json()['scripts'] == response.json()['scripts']
        assert client.post(base+'/agent-plan/approve',json={'revision':state['revision']}).json()['scripts'] == response.json()['scripts']
        assert client.get(base+'/agent-plan').json()['approved'] is True
        passing_run = client.post(base+'/runs').json()['id']
        for _ in range(250):
            check = client.get(base+'/restricted-review/'+passing_run)
            if check.status_code == 200: break
            time.sleep(.1)
        assert check.status_code == 200
        assert [j['outcome'] for j in check.json()['journeys']] == ['PASS']*3
        invalid = copy.deepcopy(suite)
        invalid['journeys'][0]['steps'][-1]['action'] = 'execute'
        assert client.put(base+'/suite',json=invalid).status_code == 422
        invalid = copy.deepcopy(suite)
        invalid['journeys'][0]['steps'].pop()
        assert client.put(base+'/suite',json=invalid).status_code == 422
        suite['journeys'][0]['steps'][-1]['value']='Not present'
        suite['journeys'][0]['safe_retry']=True
        assert client.put(base+'/suite',json=suite).status_code==200
        assert client.post(base+'/runs').status_code==409
        state=client.get(base+'/agent-plan').json()
        assert state['approved'] is False
        assert client.post(base+'/agent-plan/approve',json={'revision':state['revision']}).status_code==200
        run=client.post(base+'/runs').json()['id']
        for _ in range(250):
            rows=client.get(base+'/restricted-runs').json()
            if rows[0]['id']==run and rows[0]['status']!='RUNNING': break
            time.sleep(.1)
        assert rows[0]['status']=='READY'
        review=client.get(base+'/restricted-review/'+run).json()
        assert review['journeys'][0]['outcome']=='REPRODUCIBLE_FAILURE'
        assert review['journeys'][0]['attempts']==2
        assert [x['outcome'] for x in review['journeys'][1:]]==['PASS','PASS']
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(base+'/agent-plan').status_code==403
    finally:
        app.dependency_overrides.pop(get_current_user,None)


def test_agent_plan_rejects_other_fixture(client, monkeypatch, tmp_path):
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path));monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Scope demo','mode':'restricted_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        suite=client.post(base+'/agent-plan/propose',json={'brief':'Synthetic booking'}).json()['suite']
        suite['journeys'][0]['steps'][0]['value']='/support'
        assert client.put(base+'/suite',json=suite).status_code==200
        revision=client.get(base+'/agent-plan').json()['revision']
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code==422
        assert client.post(base+'/runs').status_code==409
    finally:
        app.dependency_overrides.pop(get_current_user,None)
