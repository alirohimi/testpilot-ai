"""Two-case local synthetic comparison; no target or boundary override exists."""
import json
import re
import secrets
import time
from pathlib import Path


def trigger_in_order(mode, close_ui, trigger):
    if mode not in {'open','closed'}:
        raise ValueError('Invalid comparison mode')
    if mode == 'closed': close_ui()
    return trigger()


def _no_browser_processes():
    for path in Path('/proc').glob('[0-9]*/comm'):
        try:
            if path.read_text().strip().lower().startswith(('chrome','chromium')):
                stat = (path.parent/'stat').read_text()
                prefix, separator, suffix = stat.rpartition(')')
                fields = suffix.split()
                if not separator or not prefix or not fields or fields[0] != 'Z':
                    return False
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError):
            return False
    return True


def _lifecycle(stage):
    allowed_exit={'START_ERROR','TIMED_OUT','EXIT_ZERO','EXIT_NONZERO'}
    try:
        data=json.loads((stage/'lifecycle.json').read_text())
        if set(data) != {'exit_category','result_state','pids_event_delta'} or data['exit_category'] not in allowed_exit or data['result_state'] not in {'MISSING','VALID','INVALID'}:
            raise ValueError('Invalid lifecycle')
        delta=data['pids_event_delta']
        if delta is not None and (type(delta) is not int or not 0 <= delta <= 100000):
            raise ValueError('Invalid counter')
        return data
    except (OSError, ValueError, KeyError, TypeError):
        return {'exit_category':'UNAVAILABLE','result_state':'UNAVAILABLE','pids_event_delta':None}


def emit_worker_evidence(mode,status,diagnostic,lifecycle):
    phases={'NONE','WORKER_UNAVAILABLE','INCONSISTENT_EVIDENCE','BROWSER_START','CONTEXT_SETUP',
            'CONTEXT_NEW','CONTEXT_ROUTE','CONTEXT_ROUTE_WS','CONTEXT_NEW_PAGE','PAGE_SET_TIMEOUT',
            'OPEN_PAGE','CLICK','FILL','VERIFY','EVIDENCE_CAPTURE'}
    if mode not in {'open','closed'} or status not in {'READY','BLOCKED','RUNNING'} or diagnostic not in phases:
        raise ValueError('Invalid evidence')
    if not isinstance(lifecycle,dict) or set(lifecycle) != {'exit_category','result_state','pids_event_delta'}:
        raise ValueError('Invalid evidence')
    if lifecycle['exit_category'] not in {'START_ERROR','TIMED_OUT','EXIT_ZERO','EXIT_NONZERO','UNAVAILABLE'} or lifecycle['result_state'] not in {'MISSING','VALID','INVALID','UNAVAILABLE'}:
        raise ValueError('Invalid evidence')
    delta=lifecycle['pids_event_delta']
    if delta is not None and (type(delta) is not int or not 0 <= delta <= 100000):
        raise ValueError('Invalid evidence')
    print('WORKER_LIFECYCLE: '+json.dumps({'mode':mode,'status':status,'diagnostic':diagnostic,**lifecycle},sort_keys=True),flush=True)


def valid_comparison_report(report):
    from .omniflow_demo import temporary_session_plan
    try:
        rows=report['journeys']
        return (set(report)=={'build_id','journeys'} and bool(re.fullmatch(r'[0-9a-f]{32}',report['build_id']))
                and len(rows)==3 and [r['name'] for r in rows]==[j['name'] for j in temporary_session_plan()['journeys']]
                and all(set(r)=={'name','outcome','reason','attempts','elapsed_ms'} and r['outcome']=='PASS'
                        and r['reason']=='ASSERTIONS_PASSED' and type(r['attempts']) is int and r['attempts']==1
                        and type(r['elapsed_ms']) is int and 0<=r['elapsed_ms']<=30000 for r in rows))
    except (TypeError, KeyError):
        return False


def run_case(mode, data_root):
    import httpx
    from playwright.sync_api import sync_playwright
    from .omniflow_isolation import independent_boundary_check
    from .omniflow_demo import temporary_session_plan
    from .omniflow_rehearsal import safe_diagnostic
    if mode not in {'open','closed'} or not independent_boundary_check():
        raise RuntimeError('Comparison unavailable')
    origin='http://127.0.0.1:8765'
    with httpx.Client(base_url=origin,timeout=5,trust_env=False) as api:
        tokens=[]
        for role in ('operator','client'):
            r=api.post('/api/v1/auth/register',json={'email':role+'@example.test','password':secrets.token_urlsafe(20)})
            r.raise_for_status();tokens.append(r.json()['access_token'])
        op={'Authorization':'Bearer '+tokens[0]};client={'Authorization':'Bearer '+tokens[1]}
        other=api.post('/release-qa/projects',headers=op,json={'name':'Other synthetic project','mode':'omniflow_fixture'});other.raise_for_status()
        if api.get('/release-qa/projects/'+other.json()['id']+'/restricted-results',headers=client).status_code != 404:
            raise RuntimeError('Project isolation failed')

        driver=sync_playwright().start()
        browser=driver.chromium.launch(args=['--disable-background-networking','--disable-component-update','--disable-sync'])
        def new_page():
            context=browser.new_context(viewport={'width':390,'height':844},service_workers='block')
            context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(origin+'/') and route.request.redirected_from is None else route.abort())
            context.route_web_socket('**/*',lambda ws:ws.close())
            page=context.new_page();page.set_default_timeout(10000)
            page.goto(origin+'/testpilot-ai/qa-projects.html');page.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[0]);page.reload()
            return context,page
        context,page=new_page()
        try:
            page.locator('#name').fill('Comparison synthetic');page.locator('#project-mode').select_option('omniflow_fixture')
            page.get_by_role('button',name='Create project').click();page.get_by_text('OmniFlow offline demo',exact=True).wait_for()
            projects=api.get('/release-qa/projects',headers=op);projects.raise_for_status()
            project=next(p['id'] for p in projects.json() if p['name']=='Comparison synthetic')
            if not re.fullmatch(r'[0-9a-f]{32}',project): raise RuntimeError('Invalid project')
            base='/release-qa/projects/'+project
            page.get_by_role('button',name='Settings',exact=True).click()
            page.locator('#client').fill('2');page.get_by_role('button',name='Add client to project').click()
            page.get_by_text('Client added.',exact=True).wait_for()
            page.locator('#agent-brief').select_option('Verify I can start a temporary session.')
            page.get_by_role('button',name='Propose test plan').click()
            page.get_by_text('Fixture planner used the selected synthetic brief.',exact=False).wait_for()
            page.get_by_role('button',name='Validate and save suite').click();page.get_by_text('Suite validated and saved.').wait_for()
            saved=api.get(base+'/suite',headers=op);saved.raise_for_status()
            if saved.json()!=temporary_session_plan() or api.post(base+'/runs',headers=op).status_code != 409:
                raise RuntimeError('Plan approval check failed')
            page.get_by_role('button',name='Approve saved test plan').click();page.get_by_text('Saved plan approved.',exact=False).wait_for()
            def close_ui():
                nonlocal context,page,browser,driver
                context.close();browser.close();driver.stop()
                deadline=time.monotonic()+5
                while time.monotonic()<deadline and not _no_browser_processes(): time.sleep(.1)
                if not _no_browser_processes(): raise RuntimeError('UI browser did not exit')
                context=page=browser=driver=None
            def trigger():
                r=api.post(base+'/runs',headers=op);r.raise_for_status();return r.json()['id']
            if mode=='open' and not browser.is_connected(): raise RuntimeError('UI browser unavailable')
            run=trigger_in_order(mode,close_ui,trigger)
            if not re.fullmatch(r'[0-9a-f]{32}',run): raise RuntimeError('Invalid run')
            status='RUNNING'
            for _ in range(700):
                rows=api.get(base+'/restricted-runs',headers=op);rows.raise_for_status()
                row=next((item for item in rows.json() if item['id']==run),None)
                if row and row['status'] in {'READY','BLOCKED'}:
                    status=row['status'];break
                time.sleep(.1)
            stage=Path(data_root)/'projects'/project/run
            lifecycle=_lifecycle(stage)
            diagnostic=safe_diagnostic(stage) if status=='BLOCKED' else 'NONE'
            emit_worker_evidence(mode,status,diagnostic,lifecycle)
            report_verified=False
            if status=='READY':
                if mode=='closed':
                    driver=sync_playwright().start()
                    browser=driver.chromium.launch(args=['--disable-background-networking','--disable-component-update','--disable-sync'])
                    context,page=new_page()
                    page.get_by_role('button',name='Comparison synthetic · operator').click()
                page.get_by_role('button',name='Run history',exact=True).click()
                page.get_by_role('button',name='Review report').wait_for(timeout=10000)
                page.get_by_role('button',name='Review report').click()
                report=api.get(base+'/restricted-review/'+run,headers=op);report.raise_for_status()
                value=report.json()
                if not valid_comparison_report(value):
                    raise RuntimeError('Unexpected comparison report')
                page.get_by_role('button',name='Record review').click();page.get_by_role('button',name='Publish report').click()
                page.locator('#notice').get_by_text('Published to assigned clients.').wait_for()
                published=api.get(base+'/restricted-results',headers=client);published.raise_for_status()
                if published.json()!=[value] or api.get(base+'/runs/'+run+'/evidence/0-flow.png',headers=client).status_code != 404:
                    raise RuntimeError('Restricted report check failed')
                report_verified=True
            output={'mode':mode,'status':status,'diagnostic':diagnostic,'report_verified':report_verified,**lifecycle}
            print('COMPARISON: '+json.dumps(output,sort_keys=True),flush=True)
        finally:
            if context: context.close()
            if browser: browser.close()
            if driver: driver.stop()
