from types import SimpleNamespace
from unittest.mock import Mock
from api.auth import get_current_user
from api.main import app
from release_qa.brief_planner import FixturePlanner


def test_brief_provider_is_explicit_and_fail_closed(client, monkeypatch, tmp_path):
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path));monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    monkeypatch.delenv('TESTPILOT_ENABLE_REAL_PLANNER', raising=False)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Planner','mode':'restricted_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        form=client.post(base+'/agent-plan/propose',json={'brief':'booking form checks','provider':'fixture'})
        submit=client.post(base+'/agent-plan/propose',json={'brief':'booking submission checks','provider':'fixture'})
        assert form.status_code == submit.status_code == 200
        assert form.json()['suite'] != submit.json()['suite']
        assert client.put(base+'/suite',json=submit.json()['suite']).status_code == 200
        revision=client.get(base+'/agent-plan').json()['revision']
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code==200
        assert client.post(base+'/agent-plan/propose',json={'brief':'unrelated website','provider':'fixture'}).status_code==422
        assert client.post(base+'/runs').status_code==409
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code==409
        assert client.post(base+'/agent-plan/propose',json={'brief':'booking form checks','provider':'openai'}).status_code==403
        assert client.post(base+'/runs').status_code==409
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.post(base+'/agent-plan/propose',json={'brief':'booking form checks'}).status_code==403
    finally:
        app.dependency_overrides.pop(get_current_user,None)


def test_provider_failure_does_not_fall_back(client, monkeypatch, tmp_path):
    import api.qa_projects as qa
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path));monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    broken=Mock();broken.generate.side_effect=RuntimeError('private failure')
    monkeypatch.setattr(qa, 'planner_for', lambda name: broken)
    try:
        project=client.post('/release-qa/projects',json={'name':'Planner','mode':'restricted_fixture'}).json()['id']
        response=client.post('/release-qa/projects/'+project+'/agent-plan/propose',json={'brief':'booking form checks','provider':'fixture'})
        assert response.status_code==503
        assert 'private failure' not in response.text
    finally:
        app.dependency_overrides.pop(get_current_user,None)


def test_plan_change_during_provider_call_rejects_stale_proposal(client, monkeypatch, tmp_path):
    import json
    import api.qa_projects as qa
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path));monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Race','mode':'restricted_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        class ChangingProvider:
            def generate(self, brief):
                with qa.database() as db:
                    db.execute('UPDATE restricted_projects SET revision=revision+1 WHERE project=?',(project,))
                return FixturePlanner().generate(brief)
        monkeypatch.setattr(qa,'planner_for',lambda name: ChangingProvider())
        response=client.post(base+'/agent-plan/propose',json={'brief':'booking form checks'})
        assert response.status_code==409
        assert client.get(base+'/agent-plan').json()['pending'] is True
        assert client.post(base+'/runs').status_code==409
    finally:
        app.dependency_overrides.pop(get_current_user,None)


def test_opt_in_model_adapter_uses_synthetic_catalog_and_rejects_outage(client, monkeypatch, tmp_path):
    import json
    import openai
    from unittest.mock import Mock
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path));monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    monkeypatch.setenv('TESTPILOT_ENABLE_REAL_PLANNER','1');monkeypatch.setenv('TESTPILOT_PLANNER_MODEL','dummy-model');monkeypatch.setenv('OPENAI_API_KEY','dummy-key')
    fake=Mock()
    fake.chat.completions.create.return_value.choices=[Mock(message=Mock(content=FixturePlanner().generate('booking form checks')))]
    monkeypatch.setattr(openai,'OpenAI',lambda **kwargs: fake)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Model fixture','mode':'restricted_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        response=client.post(base+'/agent-plan/propose',json={'brief':'booking form checks','provider':'openai'})
        assert response.status_code==200 and response.json()['planner']=='openai'
        assert client.get(base+'/agent-plan').json()['planner']=='openai'
        assert fake.chat.completions.create.call_args.kwargs['messages'][1]['content']=='booking form checks'
        assert client.put(base+'/suite',json=response.json()['suite']).status_code==200
        revision=client.get(base+'/agent-plan').json()['revision']
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code==200
        fake.chat.completions.create.side_effect=RuntimeError('private error')
        failed=client.post(base+'/agent-plan/propose',json={'brief':'booking form checks','provider':'openai'})
        assert failed.status_code==503 and 'private error' not in failed.text
        assert client.post(base+'/runs').status_code==409
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code==409
    finally:
        app.dependency_overrides.pop(get_current_user,None)


def test_omniflow_briefs_propose_editable_approvable_plans(client, monkeypatch, tmp_path):
    from release_qa.omniflow_demo import demo_plan, expense_activity_plan, temporary_session_plan
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path));monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    monkeypatch.delenv('TESTPILOT_ENABLE_REAL_PLANNER', raising=False)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Omni briefs','mode':'omniflow_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        session=client.post(base+'/agent-plan/propose',json={'brief':'Verify I can start a temporary session.','provider':'fixture'})
        assert session.status_code==200 and session.json()['suite']==temporary_session_plan()
        assert not any(step['action']=='fill' for journey in session.json()['suite']['journeys'] for step in journey['steps'])
        assert client.put(base+'/suite',json=session.json()['suite']).status_code==200
        revision=client.get(base+'/agent-plan').json()['revision']
        assert client.post(base+'/agent-plan/approve',json={'revision':revision-1}).status_code==409
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code==200
        expense=client.post(base+'/agent-plan/propose',json={'brief':'Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.','provider':'fixture'})
        assert expense.status_code==200 and expense.json()['suite']==expense_activity_plan()
        assert expense.json()['suite']['journeys'][2]['steps'][-1]=={'action':'verify','value':'Synthetic Cafe'}
        assert client.put(base+'/suite',json=expense.json()['suite']).status_code==200
        revision=client.get(base+'/agent-plan').json()['revision']
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code==200
        legacy=client.post(base+'/agent-plan/propose',json={'brief':'omniflow synthetic','provider':'fixture'})
        assert legacy.status_code==200 and legacy.json()['suite']==demo_plan()
        assert client.post(base+'/agent-plan/propose',json={'brief':'Delete all my expenses.','provider':'fixture'}).status_code==422
        assert client.post(base+'/agent-plan/propose',json={'brief':'Verify I can start a temporary session.','provider':'openai'}).status_code==403
    finally:
        app.dependency_overrides.pop(get_current_user,None)
