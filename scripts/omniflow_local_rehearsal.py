"""Developer-only offline OmniFlow smoke rehearsal with synthetic data.

This is not the TestPilot staging runner or an isolation guarantee. It starts
an existing local checkout without cloud configuration and allows the browser
only the loopback development server. It does not publish or contact clients.
"""
import json
import os
import socket
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

CHECKOUT = Path('/workspace/omniflow-testpilot-candidate')
OUTPUT_DIR = Path('/workspace/testpilot-pilot-previews')


def main():
    if not (CHECKOUT / 'node_modules' / '.bin' / 'vite').exists():
        raise RuntimeError('Local OmniFlow dependencies are unavailable')
    if any((CHECKOUT / name).exists() for name in ('.env', '.env.local', '.env.development', '.env.development.local')):
        raise RuntimeError('Remove local environment configuration from the disposable checkout before rehearsal')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    origin = f'http://127.0.0.1:{port}'
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=CHECKOUT, text=True).strip()
    checks = []
    with tempfile.TemporaryDirectory(prefix='omniflow-demo-home-') as home:
        env = {'PATH': os.environ['PATH'], 'HOME': home, 'NODE_ENV': 'development'}
        server = subprocess.Popen(['npm','run','dev','--','--host','127.0.0.1','--port',str(port),'--strictPort'], cwd=CHECKOUT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            for _ in range(100):
                try:
                    with urlopen(origin+'/', timeout=1) as response:
                        if response.status == 200: break
                except (URLError, TimeoutError):
                    time.sleep(.1)
            else:
                raise RuntimeError('Local fixture server did not start')
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path='/usr/bin/chromium', args=['--disable-background-networking','--disable-component-update','--disable-sync'])
                context = browser.new_context(service_workers='block')
                blocked = []
                def restrict(route):
                    if route.request.url.startswith(origin+'/'):
                        route.continue_()
                    else:
                        blocked.append(1); route.abort()
                context.route('**/*', restrict)
                if not hasattr(context, 'route_web_socket'):
                    raise RuntimeError('WebSocket interception is unavailable')
                context.route_web_socket('**/*', lambda ws: ws.close())
                page = context.new_page(); page.set_default_timeout(8000)
                started = time.monotonic(); page.goto(origin+'/', wait_until='domcontentloaded')
                page.get_by_role('button',name='Start session').click()
                page.get_by_text('Temporary session',exact=False).first.wait_for()
                checks.append({'journey':'Start a temporary session','outcome':'PASS','reason':'ASSERTIONS_PASSED','attempts':1,'elapsed_ms':int((time.monotonic()-started)*1000)})
                started = time.monotonic(); page.get_by_role('button',name='Add expense').click()
                page.locator('input[type=number]').fill('12.50'); page.get_by_placeholder('e.g. Grab').fill('Synthetic Cafe')
                page.get_by_role('button',name='Save expense').click()
                page.get_by_text('Expense saved',exact=False).wait_for()
                page.get_by_text('Synthetic Cafe',exact=True).first.wait_for()
                checks.append({'journey':'Add a dummy expense','outcome':'PASS','reason':'ASSERTIONS_PASSED','attempts':1,'elapsed_ms':int((time.monotonic()-started)*1000)})
                started = time.monotonic(); page.get_by_role('button',name='Activity',exact=True).click()
                page.get_by_text('Synthetic Cafe',exact=True).first.wait_for()
                page.get_by_text('1 total',exact=True).wait_for()
                checks.append({'journey':'View the expense in activity','outcome':'PASS','reason':'ASSERTIONS_PASSED','attempts':1,'elapsed_ms':int((time.monotonic()-started)*1000)})
                page.reload(wait_until='domcontentloaded');page.get_by_role('button',name='Start session').wait_for()
                browser.close()
            run_id = uuid.uuid4().hex
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            output = OUTPUT_DIR / ('omniflow-local-'+run_id+'.json')
            output.write_text(json.dumps({'run_id':run_id,'project':'OmniFlow synthetic local','source_commit':commit,'status':'PASS','checks':checks,'blocked_browser_requests':len(blocked),'reviewed':False,'release_decision':'Client decides','delivery':'Local rehearsal only; not reviewed or published'},indent=2)+'\n')
            print('PASS: three local dummy checks; temporary session cleared after reload.')
            print('Local report:', output)
        finally:
            os.killpg(server.pid, 15)
            server.wait(timeout=10)


if __name__ == '__main__':
    main()
