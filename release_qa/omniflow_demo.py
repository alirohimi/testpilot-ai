"""Fixed, synthetic OmniFlow adapter; execution remains unconditionally gated."""
import copy
import json
import multiprocessing
import time
from pathlib import Path

ORIGIN = 'http://127.0.0.1:4173'


def _pid_limit_events():
    try:
        fields = dict(line.split() for line in Path('/sys/fs/cgroup/pids.events').read_text().splitlines())
        return int(fields['max'])
    except (OSError, ValueError, KeyError):
        return None


def browser_start_reason(message, before, after):
    if before is not None and after is not None and after > before:
        return 'PID_LIMIT_EVENT'
    text = message.lower()
    if "executable doesn't exist" in text or 'executable does not exist' in text:
        return 'EXECUTABLE_MISSING'
    if 'no usable sandbox' in text or 'sandbox is not supported' in text:
        return 'SANDBOX'
    if 'error while loading shared libraries' in text:
        return 'MISSING_LIBRARY'
    if 'permission denied' in text:
        return 'PERMISSION'
    if 'resource temporarily unavailable' in text or 'pthread_create' in text:
        return 'RESOURCE_LIMIT'
    if 'target page, context or browser has been closed' in text:
        return 'BROWSER_CLOSED'
    return 'OTHER'


def _start_steps():
    return [{'action': 'open', 'value': '/omniflow'}, {'action': 'click', 'target': 'Start session'}]


def _expense_steps():
    return _start_steps() + [{'action': 'click', 'target': 'Add expense'},
        {'action': 'fill', 'target': 'Amount', 'value': '12.50'},
        {'action': 'fill', 'target': 'Merchant', 'value': 'Synthetic Cafe'},
        {'action': 'click', 'target': 'Save expense'}]


def _journey(name, steps):
    return {'name': name, 'safe_retry': False, 'steps': steps}


def _verify(value):
    return {'action': 'verify', 'value': value}


def demo_plan():
    return {'journeys': [
        _journey('Start session', _start_steps() + [_verify('Temporary session')]),
        _journey('Add expense', _expense_steps() + [_verify('Expense saved')]),
        _journey('Check activity', _expense_steps() + [{'action': 'click', 'target': 'Activity'}, _verify('1 total')]),
    ]}


def temporary_session_plan():
    return {'journeys': [
        _journey('Temporary session gate', [{'action': 'open', 'value': '/omniflow'}, _verify('Start a temporary session')]),
        _journey('Start session', _start_steps() + [_verify('Temporary session')]),
        _journey('Empty activity', _start_steps() + [{'action': 'click', 'target': 'Activity'}, _verify('0 total')]),
    ]}


def expense_activity_plan():
    return {'journeys': [
        _journey('Start session', _start_steps() + [_verify('Temporary session')]),
        _journey('Add expense', _expense_steps() + [_verify('Expense saved')]),
        _journey('Check activity', _expense_steps() + [{'action': 'click', 'target': 'Activity'}, _verify('Synthetic Cafe')]),
    ]}


_TEMPLATES = [
    [{'action': 'open', 'value': '/omniflow'}, _verify('Start a temporary session')],
    _start_steps() + [_verify('Temporary session')],
    _start_steps() + [{'action': 'click', 'target': 'Activity'}, _verify('0 total')],
    _expense_steps() + [_verify('Expense saved')],
    _expense_steps() + [{'action': 'click', 'target': 'Activity'}, _verify('1 total')],
    _expense_steps() + [{'action': 'click', 'target': 'Activity'}, _verify('Synthetic Cafe')],
]


def validate_plan(plan):
    try:
        value = copy.deepcopy(plan)
        if not isinstance(value, dict) or set(value) != {'journeys'}:
            raise ValueError('Invalid OmniFlow plan')
        journeys = value['journeys']
        if not isinstance(journeys, list) or len(journeys) != 3:
            raise ValueError('Invalid OmniFlow plan')
        names = []
        for journey in journeys:
            if not isinstance(journey, dict) or set(journey) != {'name', 'safe_retry', 'steps'}:
                raise ValueError('Invalid OmniFlow plan')
            if type(journey['safe_retry']) is not bool:
                raise ValueError('Invalid OmniFlow plan')
            name = journey['name']
            if not isinstance(name, str) or not name.strip():
                raise ValueError('Invalid OmniFlow plan')
            names.append(name)
            steps = journey['steps']
            if not isinstance(steps, list):
                raise ValueError('Invalid OmniFlow plan')
            normalized = []
            for step in steps:
                item = copy.deepcopy(step)
                if item == {'action': 'verify', 'value': '2 total'}:
                    item['value'] = '1 total'
                normalized.append(item)
            if normalized not in _TEMPLATES:
                raise ValueError('Invalid OmniFlow plan')
        if len(set(names)) != 3:
            raise ValueError('Invalid OmniFlow plan')
    except (KeyError, TypeError, IndexError):
        raise ValueError('Invalid OmniFlow plan') from None
    return copy.deepcopy(plan)


def perform_step(page, step):
    action = step['action']
    if action == 'open' and step == {'action': 'open', 'value': '/omniflow'}:
        page.goto(ORIGIN + '/', wait_until='domcontentloaded')
    elif action == 'click' and step.get('target') in {'Start session', 'Add expense', 'Save expense', 'Activity'}:
        page.get_by_role('button', name=step['target'], exact=True).click()
    elif step == {'action': 'fill', 'target': 'Amount', 'value': '12.50'}:
        page.locator('input[type=number]').fill('12.50')
    elif step == {'action': 'fill', 'target': 'Merchant', 'value': 'Synthetic Cafe'}:
        page.get_by_placeholder('e.g. Grab').fill('Synthetic Cafe')
    elif action == 'verify' and step.get('value') in {'Temporary session', 'Expense saved', '1 total', '2 total', '0 total', 'Start a temporary session', 'Synthetic Cafe'}:
        from playwright.sync_api import TimeoutError as BrowserTimeout
        locator = page.get_by_text(step['value'], exact=step['value'] in {'1 total', '2 total', '0 total', 'Start a temporary session', 'Synthetic Cafe'}).first
        try:
            locator.wait_for(state='visible', timeout=2500)
            return True
        except BrowserTimeout:
            return False
    else:
        raise ValueError('Unsupported OmniFlow action')
    return True


def compile_scripts(plan):
    validate_plan(plan)
    scripts = []
    for index, journey in enumerate(plan['journeys'], 1):
        lines = ['from release_qa.omniflow_demo import perform_step', '', 'def test_journey(page):']
        for step in journey['steps']:
            lines.append('    ' + ('assert ' if step['action'] == 'verify' else '') + 'perform_step(page, ' + repr(step) + ')')
        scripts.append({'name': f'journey_{index}.py', 'content': '\n'.join(lines) + '\n'})
    return scripts


def boundary_verified():
    # This gate applies only to the bundled dummy app. No request or environment
    # variable can authorize it, and it never enables real staging.
    from .omniflow_isolation import independent_boundary_check
    return independent_boundary_check()


def _worker(stage, journeys):
    from playwright.sync_api import sync_playwright
    checks = []
    failed = []
    phase = 'BROWSER_START'
    before = _pid_limit_events()
    reason = None
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=['--disable-background-networking', '--disable-component-update', '--disable-sync'])
            def attempt(journey, retry=False):
                nonlocal phase
                started = time.monotonic()
                phase = 'CONTEXT_NEW'
                context = browser.new_context(service_workers='block')
                phase = 'CONTEXT_ROUTE'
                context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(ORIGIN + '/') and route.request.method == 'GET' and route.request.redirected_from is None else route.abort())
                phase = 'CONTEXT_ROUTE_WS'
                if not hasattr(context, 'route_web_socket'):
                    raise RuntimeError('WebSocket interception unavailable')
                context.route_web_socket('**/*', lambda ws: ws.close())
                phase = 'CONTEXT_NEW_PAGE'
                page = context.new_page()
                phase = 'PAGE_SET_TIMEOUT'
                page.set_default_timeout(8000)
                passed = False
                for step in journey['steps']:
                    phase = {'open':'OPEN_PAGE','click':'CLICK','fill':'FILL','verify':'VERIFY'}[step['action']]
                    passed = perform_step(page, step)
                proof = f'{len(checks)}-flow.png'
                phase = 'EVIDENCE_CAPTURE'
                page.screenshot(path=stage / proof, mask=[page.locator('input,textarea')])
                checks.append({'journey': journey['name'], 'passed': passed, 'proof': proof,
                    'attempt': 2 if retry else 1, 'elapsed_ms': min(30000, int((time.monotonic()-started)*1000))})
                context.close()
                return passed
            for journey in journeys:
                if not attempt(journey): failed.append(journey)
            status = 'PASS' if not failed else 'NEEDS REVIEW'
            if len(failed) == 1 and failed[0]['safe_retry']:
                status = 'INTERMITTENT' if attempt(failed[0], True) else 'REPRODUCIBLE FAILURE'
            browser.close()
    except Exception as exc:
        status = 'BLOCKED'
        if phase == 'BROWSER_START':
            reason = browser_start_reason(str(exc), before, _pid_limit_events())
    result = {'text': status + ' · synthetic demo', 'checks': checks}
    if status == 'BLOCKED': result['diagnostic'] = phase
    if reason is not None: result['browser_reason'] = reason
    (stage / 'result.json').write_text(json.dumps(result))


def run_suite(stage, journeys):
    validate_plan({'journeys': journeys})
    if not boundary_verified():
        raise RuntimeError('OmniFlow isolation boundary not verified')
    before = _pid_limit_events()
    process = multiprocessing.get_context('spawn').Process(target=_worker, args=(stage, journeys))
    try:
        process.start()
    except Exception:
        after = _pid_limit_events()
        delta = max(0,after-before) if before is not None and after is not None else None
        (stage/'lifecycle.json').write_text(json.dumps({'exit_category':'START_ERROR','result_state':'MISSING','pids_event_delta':delta}))
        raise
    process.join(60)
    timed_out = process.is_alive()
    if timed_out:
        process.kill()
        process.join()
    result = stage / 'result.json'
    state = 'MISSING'
    if result.exists():
        try:
            state = 'VALID' if isinstance(json.loads(result.read_text()),dict) else 'INVALID'
        except (OSError, ValueError):
            state = 'INVALID'
    after = _pid_limit_events()
    delta = max(0,after-before) if before is not None and after is not None else None
    exit_category = 'TIMED_OUT' if timed_out else 'EXIT_ZERO' if process.exitcode == 0 else 'EXIT_NONZERO'
    (stage/'lifecycle.json').write_text(json.dumps({'exit_category':exit_category,'result_state':state,'pids_event_delta':delta}))
    payload = json.loads(result.read_text()) if result.exists() and process.exitcode == 0 else {'text': 'BLOCKED · worker unavailable', 'checks': []}
    temp = stage / 'report.tmp'
    temp.write_text(json.dumps(payload))
    temp.replace(stage / 'slack.json')
