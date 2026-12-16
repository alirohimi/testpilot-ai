from types import SimpleNamespace
from api.auth import get_current_user
from api.main import app


def test_execution_capability_is_server_owned_and_operator_only(client, monkeypatch, tmp_path):
    from api import qa_projects
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path)); monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Omni','mode':'omniflow_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        monkeypatch.setattr(qa_projects.omniflow_demo,'boundary_verified',lambda:False)
        assert client.get(base+'/execution-capability').json()=={'available':False}
        assert client.post(base+'/execution-capability',json={'available':True}).status_code == 405
        monkeypatch.setattr(qa_projects.omniflow_demo,'boundary_verified',lambda:True)
        assert client.get(base+'/execution-capability').json()=={'available':True}
        app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=2)
        assert client.get(base+'/execution-capability').status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user,None)
