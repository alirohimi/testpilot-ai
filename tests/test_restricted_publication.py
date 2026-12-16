import secrets
import time
from types import SimpleNamespace
from api.auth import get_current_user
from api.main import app


def test_restricted_publication_is_project_scoped_and_reviewed(client, monkeypatch, tmp_path):
    monkeypatch.setenv('RELEASE_QA_HOME', str(tmp_path))
    monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS', '1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    secret = secrets.token_urlsafe(16)
    def suite(prefix):
        return {'journeys': [{'name':f'{prefix} {i}', 'safe_retry':False, 'steps':[{'action':'open','value':'/booking'}, {'action':'fill','target':'Name','value':secret}, {'action':'verify','value':'Studio booking'}]} for i in range(3)]}
    def start(base):
        r=client.post(base+'/runs'); assert r.status_code == 200
        run=r.json()['id']
        for _ in range(200):
            r=client.get(base+'/restricted-review/'+run)
            if r.status_code == 200: return run
            assert r.status_code == 409
            time.sleep(.1)
        raise AssertionError('fixture run did not complete')
    try:
        bases=[]
        for n in (1,2):
            r=client.post('/release-qa/projects',json={'name':f'Project {n}','mode':'restricted_fixture'})
            assert r.status_code == 200
            base='/release-qa/projects/'+r.json()['id']; bases.append(base)
            assert client.put(base+'/clients/'+str(n+1)).status_code == 200
            assert client.put(base+'/suite',json=suite('Journey')).status_code == 200
        first=start(bases[0])
        assert client.put(bases[0]+'/restricted-review/'+first).status_code == 200
        assert client.put(bases[0]+'/suite',json=suite('Updated')).status_code == 200
        assert client.put(bases[0]+'/runs/'+first+'/approve').status_code == 409
        new=start(bases[0]); second=start(bases[1])
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(bases[0]+'/restricted-results').json() == []
        assert client.get(bases[0]+'/runs/'+new+'/evidence/0-flow.png').status_code == 404
        assert client.get(bases[1]+'/restricted-results').status_code == 404
        assert client.get(bases[0]+'/restricted-review/'+new).status_code == 403
        assert client.get(bases[0]+'/restricted-runs').status_code == 403
        assert client.put(bases[0]+'/runs/'+new+'/approve').status_code == 403
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        assert client.put(bases[0]+'/runs/'+new+'/approve').status_code == 409
        from api.qa_projects import root
        import json
        raw_file = root() / bases[0].split('/')[-1] / new / 'slack.json'
        raw = json.loads(raw_file.read_text())
        raw['secret'] = secret
        raw['checks'][0]['unexpected'] = secret
        raw_file.write_text(json.dumps(raw))
        review = client.put(bases[0]+'/restricted-review/'+new)
        assert review.status_code == 200 and secret not in review.text
        raw['checks'][0]['elapsed_ms'] += 1
        raw_file.write_text(json.dumps(raw))
        assert client.put(bases[0]+'/runs/'+new+'/approve').status_code == 409
        raw['checks'][0]['elapsed_ms'] -= 1
        raw_file.write_text(json.dumps(raw))
        assert client.put(bases[0]+'/runs/'+new+'/approve').status_code == 200
        raw['secret'] = 'untrusted-after-approval'
        raw['checks'][0]['actual'] = secret
        raw_file.write_text(json.dumps(raw))
        assert client.put(bases[1]+'/restricted-review/'+second).status_code == 200
        assert client.put(bases[1]+'/runs/'+second+'/approve').status_code == 200
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        response=client.get(bases[0]+'/restricted-results')
        assert response.status_code == 200
        reports=response.json(); assert len(reports)==1
        assert set(reports[0]) == {'build_id','journeys'}
        assert len(reports[0]['journeys']) == 3
        assert all(set(row)=={'name','outcome','reason','attempts','elapsed_ms'} for row in reports[0]['journeys'])
        assert secret not in response.text and 'untrusted-after-approval' not in response.text
        for term in ('proof','screenshot','expected','actual','steps','selector','url'):
            assert term not in response.text.lower()
        assert client.get(bases[0]+'/results').status_code == 404
        assert client.get(bases[0]+'/runs/'+new+'/evidence/0-flow.png').status_code == 404
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=3)
        assert client.get(bases[0]+'/restricted-results').status_code == 404
        assert len(client.get(bases[1]+'/restricted-results').json()) == 1
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        assert client.put(bases[0]+'/suite',json=suite('New revision')).status_code == 200
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(bases[0]+'/restricted-results').json() == []
    finally:
        app.dependency_overrides.pop(get_current_user, None)
