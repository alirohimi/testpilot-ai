"""Offline packaged rehearsal using generated synthetic data only."""
import json
import secrets
import tempfile
from pathlib import Path

from .client_projection import project_report
from .flows import run_suite


def main():
    secret = secrets.token_urlsafe(32)
    approved = {'id': 'synthetic-plan', 'build_id': 'demo-build-1', 'journeys': [
        {'id': 'j1', 'name': 'Open support'},
        {'id': 'j2', 'name': 'Open booking'},
        {'id': 'j3', 'name': 'Complete booking'},
    ]}
    journeys = [
        {'name': 'Open support', 'safe_retry': False, 'steps': [{'action': 'open', 'value': '/support'}, {'action': 'verify', 'value': 'Support request'}]},
        {'name': 'Open booking', 'safe_retry': False, 'steps': [{'action': 'open', 'value': '/booking'}, {'action': 'verify', 'value': 'Studio booking'}]},
        {'name': 'Complete booking', 'safe_retry': False, 'steps': [{'action': 'open', 'value': '/booking'}, {'action': 'fill', 'target': 'Name', 'value': 'Synthetic user'}, {'action': 'click', 'target': 'Book'}, {'action': 'verify', 'value': 'Booking confirmed'}]},
    ]
    with tempfile.TemporaryDirectory(prefix='testpilot-rehearsal-') as directory:
        stage = Path(directory)
        run_suite(stage, journeys)
        data = json.loads((stage / 'slack.json').read_text())
        if not data['text'].startswith('PASS') or len(data['checks']) != 3:
            raise RuntimeError('Synthetic suite did not pass')
        records = []
        for plan_journey, check in zip(approved['journeys'], data['checks'], strict=True):
            if check['journey'] != plan_journey['name'] or not check['passed'] or check['attempt'] != 1:
                raise RuntimeError('Synthetic suite result mismatch')
            records.append({'id': plan_journey['id'], 'outcome': 'PASS', 'reason': 'ASSERTIONS_PASSED', 'attempts': 1, 'elapsed_ms': check['elapsed_ms'], 'raw_error': secret})
        report = project_report(approved, {'plan_id': approved['id'], 'approved': True, 'journeys': records}, sensitive_values=[secret])
        encoded = json.dumps(report)
        if secret in encoded:
            raise RuntimeError('Unexpected sensitive data')
        print(encoded)


if __name__ == '__main__':
    main()
