import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from api.auth import get_current_user
from api.main import app
from release_qa.brief_planner import FixturePlanner, PlanningError, plan_brief


def test_groq_factory_requires_explicit_opt_in_and_separate_key(monkeypatch):
    from release_qa.provider_config import ProviderDisabled, ProviderUnavailable, build_planner
    monkeypatch.delenv('TESTPILOT_ENABLE_GROQ_PLANNER', raising=False)
    monkeypatch.setenv('GROQ_API_KEY', 'dummy-groq-key')
    with pytest.raises(ProviderDisabled): build_planner('groq')
    monkeypatch.setenv('TESTPILOT_ENABLE_GROQ_PLANNER', '1')
    monkeypatch.delenv('GROQ_API_KEY')
    with pytest.raises(ProviderUnavailable): build_planner('groq')
    with pytest.raises(ProviderUnavailable): build_planner('unknown')


def test_groq_uses_fixed_endpoint_model_and_validates_result(monkeypatch):
    import openai
    from release_qa.provider_config import build_planner
    fake=Mock()
    fake.chat.completions.create.return_value.choices=[Mock(message=Mock(content=FixturePlanner().generate('omniflow temporary session')))]
    constructor=Mock(return_value=fake)
    monkeypatch.setattr(openai, 'OpenAI', constructor)
    monkeypatch.setenv('TESTPILOT_ENABLE_GROQ_PLANNER','1')
    monkeypatch.setenv('GROQ_API_KEY','dummy-groq-key')
    monkeypatch.setenv('OPENAI_BASE_URL','https://invalid.example')
    monkeypatch.setenv('TESTPILOT_PLANNER_MODEL','wrong-model')
    result=plan_brief('Verify I can start a temporary session.', build_planner('groq'))
    assert len(result['journeys']) == 3
    args=constructor.call_args.kwargs
    assert args['base_url'] == 'https://api.groq.com/openai/v1'
    assert args['api_key'] == 'dummy-groq-key' and args['max_retries'] == 0
    assert args['http_client'].trust_env is False
    call=fake.chat.completions.create.call_args.kwargs
    assert call['model'] == 'openai/gpt-oss-20b'
    assert call['messages'][1]['content'] == 'omniflow temporary session'
    fake.chat.completions.create.side_effect=RuntimeError('dummy-private-provider-error')
    with pytest.raises(PlanningError, match='Planner unavailable'):
        plan_brief('Verify I can start a temporary session.', build_planner('groq'))
    fake.chat.completions.create.side_effect=None
    fake.chat.completions.create.return_value.choices=[Mock(message=Mock(content='not json'))]
    with pytest.raises(PlanningError): plan_brief('Verify I can start a temporary session.', build_planner('groq'))


def test_api_groq_disabled_never_approves_or_leaks(client, monkeypatch, tmp_path):
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path)); monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    monkeypatch.delenv('TESTPILOT_ENABLE_GROQ_PLANNER',raising=False)
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Groq demo','mode':'omniflow_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        response=client.post(base+'/agent-plan/propose',json={'brief':'Verify I can start a temporary session.','provider':'groq'})
        assert response.status_code == 403
        assert client.post(base+'/runs').status_code == 409
        assert 'dummy-groq-key' not in response.text
    finally:
        app.dependency_overrides.pop(get_current_user,None)


def test_console_offers_explicit_groq_without_defaulting_to_it():
    from pathlib import Path
    ui=(Path(__file__).resolve().parents[1]/'web/ui/qa-projects.html').read_text()
    assert '<option value="groq">' in ui
    assert 'el("agent-provider").value = "fixture"' in ui
    assert 'proposal.planner === "groq"' in ui


def test_api_groq_mocked_rate_limit_invalidates_approval(client, monkeypatch, tmp_path):
    import openai
    monkeypatch.setenv('RELEASE_QA_HOME',str(tmp_path)); monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS','1')
    monkeypatch.setenv('TESTPILOT_ENABLE_GROQ_PLANNER','1'); monkeypatch.setenv('GROQ_API_KEY','dummy-groq-key')
    fake=Mock()
    fake.chat.completions.create.return_value.choices=[Mock(message=Mock(content=FixturePlanner().generate('omniflow temporary session')))]
    monkeypatch.setattr(openai,'OpenAI',lambda **kwargs:fake)
    app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(id=1)
    try:
        project=client.post('/release-qa/projects',json={'name':'Groq demo','mode':'omniflow_fixture'}).json()['id']
        base='/release-qa/projects/'+project
        payload={'brief':'Verify I can start a temporary session.','provider':'groq'}
        response=client.post(base+'/agent-plan/propose',json=payload)
        assert response.status_code == 200 and response.json()['planner'] == 'groq'
        assert client.put(base+'/suite',json=response.json()['suite']).status_code == 200
        revision=client.get(base+'/agent-plan').json()['revision']
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code == 200
        import httpx
        request=httpx.Request('POST','https://api.groq.com/openai/v1/chat/completions')
        response429=httpx.Response(429,request=request)
        fake.chat.completions.create.side_effect=openai.RateLimitError('rate limit dummy-private',response=response429,body=None)
        failed=client.post(base+'/agent-plan/propose',json=payload)
        assert failed.status_code == 503 and 'dummy-private' not in failed.text
        assert client.post(base+'/agent-plan/approve',json={'revision':revision}).status_code == 409
        assert client.post(base+'/runs').status_code == 409
    finally:
        app.dependency_overrides.pop(get_current_user,None)
