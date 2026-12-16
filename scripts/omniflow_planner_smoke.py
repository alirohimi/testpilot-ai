"""Separate minimal real-model planner smoke test. NOT run by default.

Sends only the two sanitized dummy briefs plus the allowlisted action
catalog below to the configured provider, then validates returned plans
against the same templates and relevance rules as the API path. It never
executes a plan in a browser.

Refuses to run unless TESTPILOT_ENABLE_REAL_PLANNER=1, a model, and an API
key are configured — do this only after explicit approval confirming the
provider call carries no charge. Mock/fixture tests are not this smoke test.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

BRIEFS = [
    'Verify I can start a temporary session.',
    'Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.',
]

CATALOG = {
    'actions': ['open', 'click', 'fill', 'verify'],
    'open_values': ['/omniflow'],
    'click_targets': ['Start session', 'Add expense', 'Save expense', 'Activity'],
    'fill_values': [
        {'target': 'Amount', 'value': '12.50'},
        {'target': 'Merchant', 'value': 'Synthetic Cafe'},
    ],
    'verify_values': [
        'Start a temporary session', 'Temporary session', 'Expense saved',
        '0 total', '1 total', 'Synthetic Cafe',
    ],
    'rules': [
        'return JSON {"journeys": [exactly 3 journeys]}',
        'each journey: {"name": str, "safe_retry": false, "steps": [...]}',
        'first step of every journey is open /omniflow',
        'exactly one verify step per journey and it is the last step',
        'use only catalog actions, targets, and values',
    ],
}


def _relevant(index, plan):
    journeys = plan['journeys']
    steps = [step for journey in journeys for step in journey['steps']]
    if index == 0:
        return not any(step.get('action') == 'fill' for step in steps) and \
            not any(step.get('target') == 'Save expense' for step in steps)
    return journeys[2]['steps'][-1] == {'action': 'verify', 'value': 'Synthetic Cafe'}


def main():
    enabled = os.getenv('TESTPILOT_ENABLE_REAL_PLANNER') == '1'
    model = os.getenv('TESTPILOT_PLANNER_MODEL', '').strip()
    if not enabled or not model or not os.getenv('OPENAI_API_KEY'):
        print('Real planner smoke not run: set TESTPILOT_ENABLE_REAL_PLANNER=1, '
              'TESTPILOT_PLANNER_MODEL and OPENAI_API_KEY only after explicit '
              'approval confirming there is no charge.', file=sys.stderr)
        return 2
    from openai import OpenAI

    from release_qa.omniflow_demo import validate_plan

    client = OpenAI(timeout=15, max_retries=0)
    for index, brief in enumerate(BRIEFS):
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {'role': 'system', 'content': (
                        'Return a synthetic test plan as JSON using only this '
                        'action catalog: ' + json.dumps(CATALOG, sort_keys=True))},
                    {'role': 'user', 'content': brief},
                ],
                response_format={'type': 'json_object'},
                max_tokens=1200,
                timeout=15,
            )
            plan = json.loads(response.choices[0].message.content)
            validate_plan(plan)
            if not _relevant(index, plan):
                raise ValueError('irrelevant plan')
        except Exception:
            print(f'SMOKE FAIL brief-{index + 1}: planner unavailable or plan rejected')
            return 1
        verifies = [j['steps'][-1]['value'] for j in plan['journeys']]
        print(f'Smoke PASS brief-{index + 1}: journeys={len(plan["journeys"])} verifies={verifies}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
