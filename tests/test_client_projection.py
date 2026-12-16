import json
import secrets
import pytest
from release_qa.client_projection import project_report, PublicationDenied


def fixtures():
    plan = {'id': 'plan-a', 'build_id': 'release-17', 'journeys': [{'id': 'j1', 'name': 'Sign in'}, {'id': 'j2', 'name': 'Create booking'}, {'id': 'j3', 'name': 'Confirm'}]}
    run = {'plan_id': 'plan-a', 'approved': True, 'journeys': [{'id': 'j1', 'outcome': 'PASS', 'reason': 'ASSERTIONS_PASSED', 'attempts': 1, 'elapsed_ms': 42}, {'id': 'j2', 'outcome': 'INTERMITTENT', 'reason': 'PASSED_ON_RETRY', 'attempts': 2, 'elapsed_ms': 160}, {'id': 'j3', 'outcome': 'BLOCKED', 'reason': 'EXECUTION_BLOCKED', 'attempts': 1, 'elapsed_ms': 10}]}
    return plan, run


def test_only_approved_plan_and_allowlisted_result_fields_are_published():
    plan, run = fixtures()
    secret = secrets.token_urlsafe(32)
    run.update({'error': secret, 'url': secret, 'logs': secret, 'screenshot': secret})
    run['journeys'][0].update({'name': secret, 'selector': secret, 'secret': secret})
    out = project_report(plan, run, sensitive_values=[secret])
    assert secret not in json.dumps(out)
    assert out == {'build_id': 'release-17', 'journeys': [
        {'name':'Sign in','outcome':'PASS','reason':'ASSERTIONS_PASSED','attempts':1,'elapsed_ms':42},
        {'name':'Create booking','outcome':'INTERMITTENT','reason':'PASSED_ON_RETRY','attempts':2,'elapsed_ms':160},
        {'name':'Confirm','outcome':'BLOCKED','reason':'EXECUTION_BLOCKED','attempts':1,'elapsed_ms':10}]}


@pytest.mark.parametrize('mutation', ['unapproved','wrong_plan','unknown_journey','duplicate','missing','bad_outcome','bad_reason','bad_attempts','bad_elapsed','mismatched_reason'])
def test_unapproved_or_untrusted_report_is_denied(mutation):
    plan, run = fixtures()
    if mutation == 'unapproved': run['approved'] = False
    if mutation == 'wrong_plan': run['plan_id'] = 'other'
    if mutation == 'unknown_journey': run['journeys'][0]['id'] = 'other'
    if mutation == 'duplicate': run['journeys'][0]['id'] = 'j2'
    if mutation == 'missing': run['journeys'].pop()
    if mutation == 'bad_outcome': run['journeys'][0]['outcome'] = 'secret'
    if mutation == 'bad_reason': run['journeys'][0]['reason'] = 'secret'
    if mutation == 'bad_attempts': run['journeys'][0]['attempts'] = True
    if mutation == 'bad_elapsed': run['journeys'][0]['elapsed_ms'] = -1
    if mutation == 'mismatched_reason': run['journeys'][0]['reason'] = 'EXECUTION_BLOCKED'
    with pytest.raises(PublicationDenied): project_report(plan, run)


def test_rejects_credential_derived_plan_labels():
    plan, run = fixtures()
    secret = secrets.token_urlsafe(32)
    plan['journeys'][0]['name'] = secret
    with pytest.raises(PublicationDenied): project_report(plan, run, sensitive_values=[secret])


def test_generated_secret_iterator_cannot_bypass_label_check():
    plan, run = fixtures()
    secret = secrets.token_urlsafe(32)
    plan['journeys'][1]['name'] = secret
    with pytest.raises(PublicationDenied):
        project_report(plan, run, sensitive_values=iter([secret]))
