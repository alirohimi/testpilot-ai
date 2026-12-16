"""Operator-reviewed, local-only OmniFlow rehearsal orchestration."""
import json
import secrets
import time
from pathlib import Path


def _data(response):
    response.raise_for_status()
    return response.json()


def review_and_publish(client, base, run_id, reviewer):
    preview = _data(client.get(f'{base}/restricted-review/{run_id}'))
    if not reviewer(preview):
        raise RuntimeError('Operator review was not approved')
    reviewed = _data(client.put(f'{base}/restricted-review/{run_id}'))
    if reviewed != preview:
        raise RuntimeError('Report changed during review')
    _data(client.put(f'{base}/runs/{run_id}/approve'))


def _reviewer(preview):
    print('Review synthetic report:', json.dumps(preview, sort_keys=True), flush=True)
    try:
        return input('Type APPROVE to publish this synthetic report: ').strip() == 'APPROVE'
    except EOFError:
        return False


def expected_outcomes(projection, failure):
    try:
        journeys = projection['journeys']
        return (len(journeys) == 3
                and all(row['outcome'] == 'PASS' and row['attempts'] == 1 for row in journeys[:2])
                and journeys[2]['outcome'] == ('REPRODUCIBLE_FAILURE' if failure else 'PASS')
                and journeys[2]['attempts'] == (2 if failure else 1))
    except (KeyError, TypeError, IndexError):
        return False


def safe_diagnostic(stage):
    allowed = {'BROWSER_START', 'CONTEXT_SETUP', 'CONTEXT_NEW', 'CONTEXT_ROUTE',
               'CONTEXT_ROUTE_WS', 'CONTEXT_NEW_PAGE', 'PAGE_SET_TIMEOUT', 'OPEN_PAGE',
               'CLICK', 'FILL', 'VERIFY', 'EVIDENCE_CAPTURE'}
    try:
        result = json.loads((stage / 'result.json').read_text())
        phase = result.get('diagnostic')
        if result.get('text', '').split(' · ')[0] in {'PASS', 'NEEDS REVIEW', 'REPRODUCIBLE FAILURE', 'INTERMITTENT'}:
            return 'INCONSISTENT_EVIDENCE'
        return phase if phase in allowed else 'WORKER_UNAVAILABLE'
    except (OSError, ValueError, TypeError, AttributeError):
        return 'WORKER_UNAVAILABLE'


def run_rehearsal(data_root):
    import httpx
    with httpx.Client(base_url='http://127.0.0.1:8765', timeout=5, trust_env=False) as client:
        tokens = []
        for role in ('operator', 'client'):
            response = client.post('/api/v1/auth/register', json={'email':f'{role}@example.test', 'password':secrets.token_urlsafe(20)})
            tokens.append(_data(response)['access_token'])
        client.headers['Authorization'] = 'Bearer ' + tokens[0]
        project = _data(client.post('/release-qa/projects', json={'name':'OmniFlow synthetic', 'mode':'omniflow_fixture'}))['id']
        base = '/release-qa/projects/' + project
        _data(client.put(base + '/clients/2'))
        suite = _data(client.post(base + '/agent-plan/propose', json={'brief':'omniflow synthetic','provider':'fixture'}))['suite']
        for failure in (False, True):
            if failure:
                suite['journeys'][2]['steps'][-1]['value'] = '2 total'
                suite['journeys'][2]['safe_retry'] = True
            _data(client.put(base + '/suite', json=suite))
            revision = _data(client.get(base + '/agent-plan'))['revision']
            _data(client.post(base + '/agent-plan/approve', json={'revision':revision}))
            run = _data(client.post(base + '/runs'))['id']
            for attempt in range(700):
                response = client.get(f'{base}/restricted-review/{run}')
                if response.status_code == 200:
                    break
                if response.status_code != 409:
                    response.raise_for_status()
                if attempt % 10 == 0:
                    statuses = _data(client.get(base + '/restricted-runs'))
                    if any(row['id'] == run and row['status'] == 'BLOCKED' for row in statuses):
                        print('Synthetic worker diagnostic:', safe_diagnostic(Path(data_root) / 'projects' / project / run), flush=True)
                        raise RuntimeError('Synthetic run blocked')
                time.sleep(.1)
            else:
                raise RuntimeError('Run is blocked or incomplete')
            projection = response.json()
            if not expected_outcomes(projection, failure):
                raise RuntimeError('Unexpected synthetic run verdict')
            review_and_publish(client, base, run, _reviewer)
            client.headers['Authorization'] = 'Bearer ' + tokens[1]
            reports = _data(client.get(base + '/restricted-results'))
            client.headers['Authorization'] = 'Bearer ' + tokens[0]
            if len(reports) != 1 or reports[0] != projection:
                raise RuntimeError('Published client result did not match review')
            print('Published local client report:', json.dumps(reports[0], sort_keys=True), flush=True)
