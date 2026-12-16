import copy
import importlib
import pytest


def adapter():
    try:
        return importlib.import_module('release_qa.omniflow_demo')
    except ModuleNotFoundError:
        pytest.fail('Dedicated OmniFlow demo adapter is missing')


def test_catalog_has_three_resettable_fixed_journeys_and_rejects_scope_changes():
    module = adapter()
    plan = module.demo_plan()
    assert len(plan['journeys']) == 3
    assert [j['name'] for j in plan['journeys']] == ['Start session', 'Add expense', 'Check activity']
    assert all(j['steps'][0] == {'action': 'open', 'value': '/omniflow'} for j in plan['journeys'])
    assert module.validate_plan(plan) == plan
    changed = copy.deepcopy(plan)
    changed['journeys'][0]['steps'][0]['value'] = 'https://example.invalid/'
    with pytest.raises(ValueError): module.validate_plan(changed)
    changed = copy.deepcopy(plan)
    changed['journeys'][2]['steps'][-1]['value'] = '2 total'
    assert module.validate_plan(changed) == changed
    changed['journeys'][2]['steps'][-1]['value'] = 'arbitrary text'
    with pytest.raises(ValueError): module.validate_plan(changed)


def test_step_executor_uses_fixed_dom_operations():
    module = adapter()
    calls = []
    class Locator:
        @property
        def first(self): return self
        def click(self): calls.append(('click',))
        def fill(self, value): calls.append(('fill', value))
        def wait_for(self, **kwargs): calls.append(('wait',))
        def is_visible(self): calls.append(('visible',)); return True
    class Page:
        def goto(self, url, **kwargs): calls.append(('goto', url))
        def get_by_role(self, role, **kwargs): calls.append(('role', role, kwargs)); return Locator()
        def get_by_text(self, text, **kwargs): calls.append(('text', text, kwargs)); return Locator()
        def get_by_placeholder(self, value): calls.append(('placeholder', value)); return Locator()
        def locator(self, selector): calls.append(('selector', selector)); return Locator()
    page = Page()
    for journey in module.demo_plan()['journeys']:
        for step in journey['steps']:
            assert module.perform_step(page, step) is not False
    assert ('goto', 'http://127.0.0.1:4173/') in calls
    assert ('selector', 'input[type=number]') in calls
    assert ('placeholder', 'e.g. Grab') in calls
    assert ('fill', '12.50') in calls and ('fill', 'Synthetic Cafe') in calls
    assert ('wait',) in calls


def test_missing_business_assertion_is_failure_not_worker_error():
    from playwright.sync_api import TimeoutError as BrowserTimeout
    class Locator:
        @property
        def first(self): return self
        def wait_for(self, **kwargs): raise BrowserTimeout('dummy timeout')
    class Page:
        def get_by_text(self, *args, **kwargs): return Locator()
    assert adapter().perform_step(Page(), {'action':'verify', 'value':'2 total'}) is False


def test_boundary_is_unconditionally_closed():
    module = adapter()
    assert module.boundary_verified() is False
    with pytest.raises(RuntimeError, match='isolation'):
        module.run_suite(None, module.demo_plan()['journeys'])


def test_worker_reports_safe_failure_phase_without_exception_text(tmp_path, monkeypatch):
    import json
    import sys
    from types import SimpleNamespace
    module = adapter()
    class Driver:
        def __enter__(self):
            def fail(**kwargs): raise RuntimeError('dummy-private-error-text')
            return SimpleNamespace(chromium=SimpleNamespace(launch=fail))
        def __exit__(self, *args): pass
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', SimpleNamespace(sync_playwright=lambda:Driver()))
    module._worker(tmp_path, module.demo_plan()['journeys'])
    report=json.loads((tmp_path/'result.json').read_text())
    assert report['diagnostic'] == 'BROWSER_START'
    assert 'dummy-private-error-text' not in json.dumps(report)


@pytest.mark.parametrize('fail_at, expected', [
    ('new_context', 'CONTEXT_NEW'),
    ('route', 'CONTEXT_ROUTE'),
    ('route_web_socket', 'CONTEXT_ROUTE_WS'),
    ('new_page', 'CONTEXT_NEW_PAGE'),
    ('set_default_timeout', 'PAGE_SET_TIMEOUT'),
])
def test_worker_reports_narrow_context_phase_without_exception_text(tmp_path, monkeypatch, fail_at, expected):
    import json
    import sys
    from types import SimpleNamespace
    module = adapter()
    def maybe(stage):
        if fail_at == stage:
            raise RuntimeError('dummy-private-error-text')
    class Page:
        def set_default_timeout(self, *args): maybe('set_default_timeout')
    class Context:
        def route(self, *args): maybe('route')
        def route_web_socket(self, *args): maybe('route_web_socket')
        def new_page(self): maybe('new_page'); return Page()
    class Browser:
        def new_context(self, **kwargs): maybe('new_context'); return Context()
        def close(self): pass
    class Playwright:
        def __enter__(self): return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kw: Browser()))
        def __exit__(self, *args): pass
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', SimpleNamespace(sync_playwright=lambda: Playwright()))
    module._worker(tmp_path, module.demo_plan()['journeys'][:1])
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['diagnostic'] == expected
    assert 'dummy-private-error-text' not in json.dumps(report)


def test_worker_launch_does_not_force_system_chromium(tmp_path, monkeypatch):
    import json
    import sys
    from types import SimpleNamespace
    module = adapter()
    seen = {}
    class Browser:
        def new_context(self, **kwargs): raise RuntimeError('dummy-private-error-text')
    def launch(**kwargs):
        seen.update(kwargs)
        return Browser()
    class Playwright:
        def __enter__(self): return SimpleNamespace(chromium=SimpleNamespace(launch=launch))
        def __exit__(self, *args): pass
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', SimpleNamespace(sync_playwright=lambda: Playwright()))
    module._worker(tmp_path, module.demo_plan()['journeys'][:1])
    assert 'executable_path' not in seen
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['diagnostic'] == 'CONTEXT_NEW'
    assert 'dummy-private-error-text' not in json.dumps(report)


def test_temporary_session_plan_validates_and_adds_no_expense():
    module = adapter()
    plan = module.temporary_session_plan()
    assert module.validate_plan(plan) == plan
    steps = [step for journey in plan['journeys'] for step in journey['steps']]
    assert not any(step['action'] == 'fill' for step in steps)
    assert not any(step.get('target') == 'Save expense' for step in steps)
    assert [j['steps'][-1]['value'] for j in plan['journeys']] == [
        'Start a temporary session', 'Temporary session', '0 total']


def test_expense_activity_plan_asserts_specific_merchant_not_count():
    module = adapter()
    plan = module.expense_activity_plan()
    assert module.validate_plan(plan) == plan
    assert plan['journeys'][2]['steps'][-2] == {'action': 'click', 'target': 'Activity'}
    assert plan['journeys'][2]['steps'][-1] == {'action': 'verify', 'value': 'Synthetic Cafe'}
    assert all(step.get('value') != '1 total' for j in plan['journeys'] for step in j['steps'])


@pytest.mark.parametrize('mutate', ['arbitrary_verify', 'other_amount', 'missing_step', 'extra_step', 'two_journeys'])
def test_validate_plan_rejects_non_template_mutations(mutate):
    module = adapter()
    plan = module.expense_activity_plan()
    if mutate == 'arbitrary_verify':
        plan['journeys'][2]['steps'][-1]['value'] = 'anything visible'
    elif mutate == 'other_amount':
        for journey in plan['journeys']:
            for step in journey['steps']:
                if step.get('target') == 'Amount':
                    step['value'] = '99.00'
    elif mutate == 'missing_step':
        plan['journeys'][1]['steps'].pop()
    elif mutate == 'extra_step':
        plan['journeys'][0]['steps'].insert(1, {'action': 'click', 'target': 'Activity'})
    elif mutate == 'two_journeys':
        plan['journeys'] = plan['journeys'][:2]
    with pytest.raises(ValueError):
        module.validate_plan(plan)


def test_step_executor_accepts_new_exact_verifications():
    module = adapter()
    seen = []
    class Locator:
        @property
        def first(self): return self
        def wait_for(self, **kwargs): seen.append(kwargs)
    class Page:
        def get_by_text(self, text, **kwargs): seen.append((text, kwargs)); return Locator()
    page = Page()
    for value in ('Start a temporary session', '0 total', 'Synthetic Cafe'):
        assert module.perform_step(page, {'action': 'verify', 'value': value}) is True
    assert (('Start a temporary session', {'exact': True}) in seen
            and ('0 total', {'exact': True}) in seen
            and ('Synthetic Cafe', {'exact': True}) in seen)


@pytest.mark.parametrize('fail_last', [False, True])
def test_worker_uses_fresh_contexts_and_reports_bounded_retry(tmp_path, monkeypatch, fail_last):
    import json
    import sys
    from types import SimpleNamespace
    module = adapter()
    contexts = []
    class Locator:
        @property
        def first(self): return self
        def click(self): pass
        def fill(self, value): pass
        def wait_for(self, **kwargs): pass
    class Page:
        def goto(self, *args, **kwargs): pass
        def get_by_role(self, *args, **kwargs): return Locator()
        def get_by_text(self, *args, **kwargs): return Locator()
        def get_by_placeholder(self, *args): return Locator()
        def locator(self, *args): return Locator()
        def set_default_timeout(self, *args): pass
        def screenshot(self, path, **kwargs): path.write_bytes(b'\x89PNG\r\n\x1a\n')
    class Context:
        def route(self, *args): pass
        def route_web_socket(self, *args): pass
        def new_page(self): return Page()
        def close(self): pass
    class Browser:
        def new_context(self, **kwargs):
            contexts.append(kwargs); return Context()
        def close(self): pass
    class Playwright:
        def __enter__(self): return SimpleNamespace(chromium=SimpleNamespace(launch=lambda **kw:Browser()))
        def __exit__(self, *args): pass
    from playwright.sync_api import TimeoutError as BrowserTimeout
    monkeypatch.setitem(sys.modules, 'playwright.sync_api', SimpleNamespace(sync_playwright=lambda:Playwright(), TimeoutError=BrowserTimeout))
    original = module.perform_step
    def perform(page, step):
        if fail_last and step == {'action':'verify','value':'2 total'}: return False
        return original(page, step)
    monkeypatch.setattr(module, 'perform_step', perform)
    plan = module.demo_plan()
    if fail_last:
        plan['journeys'][2]['steps'][-1]['value'] = '2 total'
        plan['journeys'][2]['safe_retry'] = True
    module._worker(tmp_path, plan['journeys'])
    report=json.loads((tmp_path/'result.json').read_text())
    assert report['text'].split(' · ')[0] == ('REPRODUCIBLE FAILURE' if fail_last else 'PASS')
    assert len(contexts) == (4 if fail_last else 3)
    assert all(context == {'service_workers':'block'} for context in contexts)
    assert [check['attempt'] for check in report['checks']] == ([1,1,1,2] if fail_last else [1,1,1])
