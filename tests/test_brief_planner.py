import copy
import json
from unittest.mock import Mock
import pytest
from release_qa.brief_planner import FixturePlanner, OpenAIPlanner, PlanningError, plan_brief


def test_distinct_briefs_produce_different_explicit_assertions():
    provider = FixturePlanner()
    form = plan_brief('booking form checks', provider)
    submit = plan_brief('booking submission checks', provider)
    assert form != submit
    assert form['journeys'][-1]['steps'][-1]['value'] == 'Name entered'
    assert submit['journeys'][-1]['steps'][-1]['value'] == 'Booking confirmed'
    assert plan_brief('check booking flow', provider) == submit
    with pytest.raises(PlanningError): plan_brief('check an arbitrary site', provider)


def test_provider_response_cannot_weaken_assertions_or_expand_scope():
    baseline = plan_brief('booking submission checks', FixturePlanner())
    for mutation in ('assertion', 'target', 'extra', 'missing', 'malformed'):
        candidate = copy.deepcopy(baseline)
        if mutation == 'assertion': candidate['journeys'][2]['steps'][-1]['value'] = 'Studio booking'
        if mutation == 'target': candidate['journeys'][0]['steps'][0]['value'] = '/support'
        if mutation == 'extra': candidate['journeys'][0]['steps'][0]['script'] = 'unexpected'
        if mutation == 'missing': candidate['journeys'][0]['steps'].pop()
        raw = '{' if mutation == 'malformed' else json.dumps(candidate)
        provider = Mock();provider.generate.return_value = raw
        with pytest.raises(PlanningError): plan_brief('booking submission checks', provider)
    provider = Mock();provider.generate.side_effect = RuntimeError('private provider error')
    with pytest.raises(PlanningError, match='Planner unavailable'):
        plan_brief('booking submission checks', provider)


def test_real_adapter_receives_only_fixed_synthetic_catalog_and_no_secrets():
    fake = Mock()
    fake.chat.completions.create.return_value.choices = [Mock(message=Mock(content=json.dumps(plan_brief('booking form checks', FixturePlanner()))))]
    planner = OpenAIPlanner(fake, 'test-model')
    result = plan_brief('booking form checks', planner)
    assert len(result['journeys']) == 3
    args = fake.chat.completions.create.call_args.kwargs
    assert args['model'] == 'test-model'
    assert args['messages'][1]['content'] == 'booking form checks'
    assert args['timeout'] <= 15


def test_provider_can_choose_names_and_dummy_values_without_changing_assertions():
    candidate = plan_brief('booking submission checks', FixturePlanner())
    candidate['journeys'][1]['name'] = 'Review customer name'
    candidate['journeys'][1]['steps'][1]['value'] = 'Synthetic guest'
    provider = Mock(); provider.generate.return_value = json.dumps(candidate)
    assert plan_brief('booking submission checks', provider) == candidate
    provider.generate.assert_called_once_with('booking submission checks')


def test_unsupported_brief_never_reaches_provider_and_duplicate_keys_fail():
    provider=Mock()
    with pytest.raises(PlanningError): plan_brief('private dummy password', provider)
    provider.generate.assert_not_called()
    provider.generate.return_value='{"journeys": [], "journeys": []}'
    with pytest.raises(PlanningError): plan_brief('booking form checks', provider)


def test_omniflow_briefs_produce_relevant_distinct_plans():
    from release_qa.omniflow_demo import demo_plan, expense_activity_plan, temporary_session_plan
    provider = FixturePlanner()
    session = plan_brief('Verify I can start a temporary session.', provider)
    expense = plan_brief('Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.', provider)
    assert session == temporary_session_plan()
    assert expense == expense_activity_plan()
    assert session != expense
    assert plan_brief('omniflow synthetic', provider) == demo_plan()
    session_steps = [step for journey in session['journeys'] for step in journey['steps']]
    assert not any(step['action'] == 'fill' for step in session_steps)
    assert expense['journeys'][2]['steps'][-1] == {'action': 'verify', 'value': 'Synthetic Cafe'}


def test_omniflow_brief_intent_accepts_phrasing_variants():
    from release_qa.omniflow_demo import expense_activity_plan, temporary_session_plan
    provider = FixturePlanner()
    assert plan_brief('Can I start a temporary session?', provider) == temporary_session_plan()
    assert plan_brief('please verify a temporary session starts', provider) == temporary_session_plan()
    assert plan_brief('Add an expense for Synthetic Cafe (MYR 12.50) and check it appears in Activity', provider) == expense_activity_plan()


def test_omniflow_brief_rejects_unsupported_amount_merchant_and_targets():
    provider = Mock()
    for brief in (
        'Add a MYR 99.00 expense for Synthetic Cafe and verify it appears in Activity.',
        'Add a MYR 12.50 expense for Other Cafe and verify it appears in Activity.',
        'Delete all my expenses.',
        'Open https://example.com and log in with my real account.',
    ):
        with pytest.raises(PlanningError):
            plan_brief(brief, provider)
    provider.generate.assert_not_called()


def test_omniflow_provider_cannot_weaken_assertions_and_receives_only_catalog_key():
    baseline = plan_brief('Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.', FixturePlanner())
    weakened = copy.deepcopy(baseline)
    weakened['journeys'][2]['steps'][-1]['value'] = '1 total'
    provider = Mock(); provider.generate.return_value = json.dumps(weakened)
    with pytest.raises(PlanningError):
        plan_brief('Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.', provider)
    provider.generate.assert_called_once_with('omniflow expense in activity')
    session = plan_brief('Verify I can start a temporary session.', FixturePlanner())
    expanded = copy.deepcopy(session)
    expanded['journeys'][1]['steps'].insert(2, {'action': 'fill', 'target': 'Merchant', 'value': 'Synthetic Cafe'})
    provider = Mock(); provider.generate.return_value = json.dumps(expanded)
    with pytest.raises(PlanningError):
        plan_brief('Verify I can start a temporary session.', provider)


def test_retry_flag_must_be_explicit_boolean():
    candidate=plan_brief('booking form checks', FixturePlanner())
    candidate['journeys'][0]['safe_retry']=0
    provider=Mock();provider.generate.return_value=json.dumps(candidate)
    with pytest.raises(PlanningError): plan_brief('booking form checks', provider)
