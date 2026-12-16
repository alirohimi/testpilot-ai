import time
from types import SimpleNamespace
from api.auth import get_current_user
from api.main import app


def test_three_journey_suite_and_client_authorization(client, monkeypatch, tmp_path):
    monkeypatch.setenv('RELEASE_QA_HOME', str(tmp_path))
    monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS', '1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post('/release-qa/projects', json={'name': 'Suite'}).json()['id']
        base = f'/release-qa/projects/{project}'
        client.put(base + '/clients/2')
        steps = [{'action':'open','value':'/support'}, {'action':'verify','value':'Support request'}]
        suite = {'journeys':[{'name':f'Journey {n}', 'safe_retry':False, 'steps':steps} for n in range(1,4)]}
        assert client.put(base + '/suite', json={'journeys':suite['journeys'][:2]}).status_code == 422
        assert client.put(base + '/suite', json=suite).status_code == 200
        assert client.get(base + '/suite').json() == suite
        run = client.post(base + '/runs').json()['id']
        for _ in range(200):
            report=client.get(base+'/results').json()[0]
            if report['status'] != 'RUNNING': break
            time.sleep(.1)
        assert report['status'] == 'PASS'
        assert [x['journey'] for x in report['checks']] == ['Journey 1','Journey 2','Journey 3']
        evidence=base+'/runs/'+run+'/evidence/'+report['checks'][0]['proof']
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(base+'/results').json() == []
        assert client.get(evidence).status_code == 404
        assert client.get(base+'/suite').status_code == 403
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        assert client.put(base+'/runs/'+run+'/approve').status_code == 200
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(evidence).content.startswith(b'\x89PNG')
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=3)
        assert client.get(evidence).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_retry_is_only_used_for_explicitly_safe_single_failure(client, monkeypatch, tmp_path):
    monkeypatch.setenv('RELEASE_QA_HOME', str(tmp_path))
    monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS', '1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        for safe, expected, count in [(False, 'NEEDS REVIEW', 3), (True, 'REPRODUCIBLE FAILURE', 4)]:
            project=client.post('/release-qa/projects',json={'name': 'Retry demo'}).json()['id']
            base=f'/release-qa/projects/{project}'
            journeys=[]
            for n in range(3):
                journeys.append({'name':f'Journey {n+1}','safe_retry':safe and n == 1,'steps':[{'action':'open','value':'/support'},{'action':'verify','value':'Missing text' if n==1 else 'Support request'}]})
            assert client.put(base+'/suite',json={'journeys':journeys}).status_code==200
            client.post(base+'/runs')
            for _ in range(250):
                report=client.get(base+'/results').json()[0]
                if report['status']!='RUNNING':break
                time.sleep(.1)
            assert report['status']==expected
            assert len(report['checks'])==count
            assert all(client.get(base+'/runs/'+report['id']+'/evidence/'+c['proof']).status_code==200 for c in report['checks'])
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_suite_retry_pass_is_intermittent(monkeypatch, tmp_path):
    import json
    from release_qa import flows

    journeys=[{'name':f'J{n}', 'safe_retry':n==1, 'steps':[]} for n in range(3)]
    state={'calls':0}
    def fake_worker(stage, steps):
        state['calls']+=1
        passed=state['calls'] != 2
        (stage/'0-flow.png').write_bytes(b'\x89PNG\r\n\x1a\n')
        (stage/'result.json').write_text(json.dumps({'text': ('PASS' if passed else 'NEEDS REVIEW')+' · synthetic demo', 'checks':[{'proof':'0-flow.png','actual':'Text present' if passed else 'Text absent','passed':passed}]}))
    monkeypatch.setattr(flows,'worker',fake_worker)
    flows.suite_worker(tmp_path, journeys)
    result=json.loads((tmp_path/'result.json').read_text())
    assert result['text'].startswith('INTERMITTENT')
    assert len(result['checks'])==4
    assert state['calls']==4


def test_suite_stops_when_worker_is_blocked(monkeypatch, tmp_path):
    import json
    from release_qa import flows
    calls = []
    def blocked_worker(stage, steps):
        calls.append(1)
        (stage / 'result.json').write_text(json.dumps({'text': 'BLOCKED · synthetic demo', 'checks': []}))
    monkeypatch.setattr(flows, 'worker', blocked_worker)
    flows.suite_worker(tmp_path, [{'name': 'J', 'safe_retry': True, 'steps': []}] * 3)
    assert json.loads((tmp_path / 'result.json').read_text())['text'].startswith('BLOCKED')
    assert len(calls) == 1
