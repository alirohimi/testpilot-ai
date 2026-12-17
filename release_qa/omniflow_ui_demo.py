"""Interactive private UI rehearsal against the fixed isolated synthetic app."""
import json
import re
import secrets
import time
from pathlib import Path

BRIEFS = ('Verify I can start a temporary session.',
          'Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.')


def require_review(reviewer, content):
    if not reviewer(content):
        raise RuntimeError('Operator review was not approved')


def valid_client_report(report):
    try:
        return (set(report) == {'build_id','journeys'} and isinstance(report['build_id'],str)
                and len(report['journeys']) == 3
                and all(set(row) == {'name','outcome','reason','attempts','elapsed_ms'} for row in report['journeys']))
    except (TypeError, KeyError):
        return False


def approved_plan_matches(index, plan):
    from .omniflow_demo import expense_activity_plan, temporary_session_plan
    if index not in (0, 1, 2):
        return False
    expected = temporary_session_plan() if index == 0 else expense_activity_plan()
    if index == 2:
        expected['journeys'][2]['steps'][-1]['value'] = '2 total'
        expected['journeys'][2]['safe_retry'] = True
    return plan == expected


def safe_run_diagnostic(rows, data_root, project):
    from .omniflow_rehearsal import safe_diagnostic
    try:
        row = rows[0]
        status = row['status']
        run_id = row['id']
        if status not in {'RUNNING','READY','BLOCKED','REVIEWED','PUBLISHED','STALE'}:
            return 'UNAVAILABLE'
        if not re.fullmatch(r'[0-9a-f]{32}',project) or not re.fullmatch(r'[0-9a-f]{32}',run_id):
            return 'UNAVAILABLE'
        if status == 'BLOCKED':
            if data_root is None:
                return 'BLOCKED:WORKER_UNAVAILABLE'
            stage = Path(data_root)/'projects'/project/run_id
            phase = safe_diagnostic(stage)
            if phase == 'BROWSER_START':
                try:
                    reason = json.loads((stage/'result.json').read_text()).get('browser_reason')
                    allowed = {'PID_LIMIT_EVENT','EXECUTABLE_MISSING','SANDBOX','MISSING_LIBRARY','PERMISSION','RESOURCE_LIMIT','BROWSER_CLOSED','OTHER'}
                    return 'BLOCKED:BROWSER_START:' + (reason if reason in allowed else 'OTHER')
                except (OSError, ValueError, TypeError, AttributeError):
                    return 'BLOCKED:BROWSER_START:OTHER'
            return 'BLOCKED:' + phase
        return status
    except (KeyError, TypeError, IndexError):
        return 'UNAVAILABLE'


def _review(content):
    print('Review synthetic plan or restricted report:', content, flush=True)
    try:
        return input('Type APPROVE to continue: ').strip() == 'APPROVE'
    except EOFError:
        return False


def run_with_ui_closed(close_ui, trigger, wait, reopen):
    close_ui()
    run = trigger()
    wait(run)
    reopen()
    return run


def run_ui_rehearsal(data_root=None):
    import httpx
    from playwright.sync_api import sync_playwright
    from .omniflow_comparison import _no_browser_processes
    from .omniflow_isolation import independent_boundary_check
    if not independent_boundary_check():
        raise RuntimeError('Isolation unavailable')
    origin='http://127.0.0.1:8765'
    with httpx.Client(base_url=origin, timeout=5, trust_env=False) as api:
        tokens=[]
        for role in ('operator','client'):
            response=api.post('/api/v1/auth/register',json={'email':role+'@example.test','password':secrets.token_urlsafe(20)})
            response.raise_for_status(); tokens.append(response.json()['access_token'])
        operator={'Authorization':'Bearer '+tokens[0]}; client={'Authorization':'Bearer '+tokens[1]}
        other=api.post('/release-qa/projects',headers=operator,json={'name':'Other synthetic project','mode':'omniflow_fixture'})
        other.raise_for_status(); other_base='/release-qa/projects/'+other.json()['id']
        if api.get(other_base+'/restricted-results',headers=client).status_code != 404:
            raise RuntimeError('Project isolation failed')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(args=['--disable-background-networking','--disable-component-update','--disable-sync'])
            context=browser.new_context(viewport={'width':390,'height':844},service_workers='block')
            context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') and route.request.redirected_from is None else route.abort())
            context.route_web_socket('**/*',lambda ws:ws.close())
            page=context.new_page();page.set_default_timeout(10000)
            page.goto(origin+'/testpilot-ai/qa-projects.html');page.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[0]);page.reload()
            page.locator('#name').fill('Private OmniFlow rehearsal');page.locator('#project-mode').select_option('omniflow_fixture')
            page.get_by_role('button',name='Create project').click()
            page.get_by_text('OmniFlow offline demo',exact=True).wait_for()
            projects=api.get('/release-qa/projects',headers=operator);projects.raise_for_status()
            project=next(row['id'] for row in projects.json() if row['name']=='Private OmniFlow rehearsal')
            base='/release-qa/projects/'+project
            page.get_by_role('button',name='Settings',exact=True).click()
            page.locator('#client').fill('2');page.get_by_role('button',name='Add client to project').click()
            page.get_by_text('Client added.',exact=True).wait_for()
            last_run=None
            for index in range(3):
                if index < 2:
                    page.locator('#agent-brief').select_option(BRIEFS[index])
                    page.get_by_role('button',name='Propose test plan').click()
                    page.get_by_text('Fixture planner used the selected synthetic brief.',exact=False).wait_for()
                else:
                    page.get_by_role('button',name='Steps',exact=True).click()
                    page.locator('#journey-select').select_option('2');page.locator('#safe-retry').check()
                    page.locator('[data-step-card="7"]').click();page.get_by_label('Value 8').fill('2 total')
                    page.get_by_role('button',name='Done',exact=True).click()
                page.get_by_role('button',name='Validate and save suite').click()
                page.get_by_text('Suite validated and saved.').wait_for()
                saved=api.get(base+'/suite',headers=operator);saved.raise_for_status()
                if not approved_plan_matches(index,saved.json()):
                    raise RuntimeError('Saved plan differs from the selected synthetic brief')
                if api.post(base+'/runs',headers=operator).status_code != 409:
                    raise RuntimeError('Unapproved plan was allowed')
                if last_run and api.get(base+'/restricted-review/'+last_run,headers=operator).status_code != 409:
                    raise RuntimeError('Stale report was available')
                require_review(_review, page.locator('#agent-plan-summary').inner_text())
                page.get_by_role('button',name='Approve saved test plan').click()
                page.get_by_text('Saved plan approved.',exact=False).wait_for()
                def close_ui():
                    nonlocal context, browser, page
                    context.close(); browser.close()
                    context = browser = page = None
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline and not _no_browser_processes(): time.sleep(.1)
                    if not _no_browser_processes(): raise RuntimeError('UI browser did not exit')

                def trigger():
                    response = api.post(base+'/runs',headers=operator); response.raise_for_status()
                    run_id = response.json()['id']
                    if not re.fullmatch(r'[0-9a-f]{32}',run_id): raise RuntimeError('Invalid run')
                    print('Run triggered via authenticated local API with UI browser closed',flush=True)
                    return run_id

                def wait_for_run(run_id):
                    deadline = time.monotonic() + 70
                    rows = []
                    while time.monotonic() < deadline:
                        response = api.get(base+'/restricted-runs',headers=operator); response.raise_for_status()
                        rows = response.json()
                        row = next ( (row for row in rows if row['id'] == run_id), None )
                        if row and row['status'] == 'READY': return
                        if row and row['status'] != 'RUNNING': break
                        time.sleep(.1)
                    print('Synthetic UI run diagnostic:',safe_run_diagnostic(rows,data_root,project),flush=True)
                    raise RuntimeError('Synthetic run unavailable')

                def reopen():
                    nonlocal context, browser, page
                    browser=pw.chromium.launch(args=['--disable-background-networking','--disable-component-update','--disable-sync'])
                    context=browser.new_context(viewport={'width':390,'height':844},service_workers='block')
                    context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') and route.request.redirected_from is None else route.abort())
                    context.route_web_socket('**/*',lambda ws:ws.close())
                    page=context.new_page();page.set_default_timeout(10000)
                    page.goto(origin+'/testpilot-ai/qa-projects.html');page.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[0]);page.reload()
                    page.get_by_role('button',name='Private OmniFlow rehearsal · operator').click()
                    page.get_by_role('button',name='Run history',exact=True).click()

                run=run_with_ui_closed(close_ui,trigger,wait_for_run,reopen)
                page.get_by_role('button',name='Review report').wait_for(timeout=10000)
                page.get_by_role('button',name='Review report').click()
                projection=api.get(base+'/restricted-review/'+run,headers=operator);projection.raise_for_status()
                report=projection.json()
                expected=['PASS','PASS','REPRODUCIBLE_FAILURE' if index == 2 else 'PASS']
                if not valid_client_report(report) or [j['name'] for j in report['journeys']] != [j['name'] for j in saved.json()['journeys']] or [j['outcome'] for j in report['journeys']] != expected or report['journeys'][2]['attempts'] != (2 if index == 2 else 1):
                    raise RuntimeError('Unexpected run outcome')
                require_review(_review,json.dumps(report,sort_keys=True))
                page.get_by_role('button',name='Record review').click();page.get_by_role('button',name='Publish report').click()
                page.locator('#notice').get_by_text('Published to assigned clients.').wait_for()
                published=api.get(base+'/restricted-results',headers=client);published.raise_for_status()
                if published.json() != [report] or api.get(base+'/runs/'+run+'/evidence/0-flow.png',headers=client).status_code != 404:
                    raise RuntimeError('Restricted publication failed')
                client_context=browser.new_context(viewport={'width':390,'height':844},service_workers='block')
                client_context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') and route.request.redirected_from is None else route.abort())
                client_context.route_web_socket('**/*',lambda ws:ws.close())
                client_page=client_context.new_page();client_page.goto(origin+'/testpilot-ai/qa-projects.html')
                client_page.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[1]);client_page.reload()
                client_page.get_by_role('button',name='Private OmniFlow rehearsal · client').click()
                client_page.locator('.restricted-journey').first.wait_for()
                if client_page.locator('.restricted-journey').count() != 3 or client_page.get_by_role('button',name='Publish report').count() != 0:
                    raise RuntimeError('Client view is invalid')
                client_context.close()
                print('Published synthetic client report:',json.dumps(report,sort_keys=True),flush=True)
                last_run=run
                page.get_by_role('button',name='Settings',exact=True).click()
            browser.close()
