"""Narrow, fixture-only planning with an opt-in provider adapter.

Real execution is disabled by default at the API. Original user text is never
sent to a provider; only one of two fixed synthetic catalog names is sent.
"""
import copy
import json
import re
from typing import Protocol

from .agentic import propose_booking


class PlanningError(ValueError):
    pass


ALIASES = {
    'check booking flow': 'booking submission checks',
    'synthetic booking': 'booking submission checks',
    'booking form checks': 'booking form checks',
    'booking submission checks': 'booking submission checks',
}


def canonical_brief(brief):
    if not isinstance(brief, str):
        raise PlanningError('Unsupported synthetic brief')
    result = ALIASES.get(brief.strip().casefold())
    if result is None:
        raise PlanningError('Unsupported synthetic brief')
    return result


def fixture_contract(key):
    plan = copy.deepcopy(propose_booking())
    if key == 'booking form checks':
        plan['journeys'][2] = {
            'name': 'Enter another name', 'safe_retry': False,
            'steps': [
                {'action': 'open', 'value': '/booking'},
                {'action': 'fill', 'target': 'Name', 'value': 'Synthetic guest'},
                {'action': 'verify', 'value': 'Name entered'},
            ],
        }
    elif key != 'booking submission checks':
        raise PlanningError('Unsupported synthetic brief')
    return plan


class Provider(Protocol):
    def generate(self, brief: str) -> str: ...


class FixturePlanner:
    def generate(self, brief: str) -> str:
        return json.dumps(fixture_contract(brief))


class OpenAIPlanner:
    """Provider adapter. Construct only after explicit external-call authorization."""
    def __init__(self, client, model: str):
        if not model:
            raise PlanningError('Planner unavailable')
        self._client, self._model = client, model

    def generate(self, brief: str) -> str:
        contract = fixture_contract(brief)
        response = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {'role': 'system', 'content': 'Return a synthetic test plan as JSON with the same actions, targets, order and assertions as this contract. You may choose concise journey names and either Synthetic user or Synthetic guest for name inputs. Do not add fields: ' + json.dumps(contract, sort_keys=True)},
                {'role': 'user', 'content': brief},
            ],
            response_format={'type': 'json_object'},
            max_tokens=1200,
            timeout=15,
        )
        return response.choices[0].message.content


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise PlanningError('Invalid planner response')
        result[key] = value
    return result


def plan_brief(brief: str, provider: Provider):
    key = canonical_brief(brief)
    expected = fixture_contract(key)
    try:
        raw = provider.generate(key)
    except Exception:
        raise PlanningError('Planner unavailable') from None
    try:
        if not isinstance(raw, str) or len(raw) > 12000:
            raise PlanningError('Invalid planner response')
        parsed = json.loads(raw, object_pairs_hook=_no_duplicate_keys)
        if not isinstance(parsed, dict) or set(parsed) != {'journeys'} or not isinstance(parsed['journeys'], list) or len(parsed['journeys']) != 3:
            raise PlanningError('Invalid planner response')
        normalized = copy.deepcopy(parsed)
        names = []
        for actual, required in zip(normalized['journeys'], expected['journeys'], strict=True):
            if not isinstance(actual, dict) or set(actual) != {'name', 'safe_retry', 'steps'}:
                raise PlanningError('Invalid planner response')
            name = actual['name']
            if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}', name):
                raise PlanningError('Invalid planner response')
            if actual['safe_retry'] is not False:
                raise PlanningError('Invalid planner response')
            names.append(name)
            actual['name'] = required['name']
            if not isinstance(actual['steps'], list) or len(actual['steps']) != len(required['steps']):
                raise PlanningError('Planner response does not match approved fixture criteria')
            for step, expected_step in zip(actual['steps'], required['steps'], strict=True):
                if not isinstance(step, dict) or set(step) != set(expected_step):
                    raise PlanningError('Invalid planner response')
                if step.get('action') == 'fill' and step.get('value') in ('Synthetic user', 'Synthetic guest'):
                    step['value'] = expected_step['value']
        if len(set(names)) != 3 or normalized != expected:
            raise PlanningError('Planner response does not match approved fixture criteria')
    except (json.JSONDecodeError, TypeError, RecursionError, KeyError):
        raise PlanningError('Invalid planner response') from None
    return parsed
