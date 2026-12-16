"""Browser rehearsal of a three-journey synthetic suite."""
import os
import socket
import subprocess
import sys
import time
import httpx
import pytest
playwright = pytest.importorskip('playwright.sync_api')

@pytest.mark.parametrize('width', [390, 1440])
def test_operator_and_client_suite(tmp_path, width):
    sock=socket.socket(); sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]; sock.close()
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ, RELEASE_QA_HOME=str(tmp_path/'data'), RELEASE_QA_OPERATOR_IDS='1', DATABASE_URL=f'sqlite:///{tmp_path}/app.db', PYTHONPATH='.:src')
    env.pop('TESTING',None)
    process=subprocess.Popen([sys.executable,'-m','uvicorn','api.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                if httpx.get(base+'/docs').status_code==200: break
            except httpx.ConnectError: time.sleep(.1)
        tokens=[]
        for who in ('operator','client'):
            r=httpx.post(base+'/api/v1/auth/register',json={'email':who+'@example.test','password':'password123'})
            assert r.status_code==200
            tokens.append(r.json()['access_token'])
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path='/usr/bin/chromium')
            page=browser.new_page(viewport={'width':width,'height':844})
            page.goto(base+'/testpilot-ai/qa-projects.html')
            page.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[0]);page.reload()
            page.locator('#name').fill('Release suite');page.get_by_role('button',name='Create project').click()
            page.get_by_role('button',name='Build journey').click()
            for n in range(3):
                page.locator('#journey-select').select_option(str(n))
                page.locator('#journey-name').fill('Check '+str(n+1))
                page.get_by_role('button',name='Add step').click()
                if n == 0:
                    page.get_by_label('Route 1').select_option('/support')
                page.get_by_role('button',name='Done',exact=True).click()
                if n == 2:
                    page.get_by_role('button',name='Add step').click()
                    page.get_by_label('Target 2').fill('Name')
                    page.get_by_label('Value 2').fill('Synthetic name')
                    page.get_by_role('button',name='Done',exact=True).click()
                    page.get_by_role('button',name='Add step').click()
                    page.get_by_label('Action 3').select_option('click')
                    page.get_by_label('Target 3').fill('Book')
                    page.get_by_role('button',name='Done',exact=True).click()
                step = 4 if n == 2 else 2
                page.get_by_role('button',name='Add step').click()
                page.get_by_label(f'Action {step}').select_option('verify')
                page.get_by_label(f'Value {step}').fill(['Support request', 'Studio booking', 'Booking confirmed'][n])
                page.get_by_role('button',name='Done',exact=True).click()
            page.get_by_role('button',name='Validate and save suite').click()
            page.get_by_text('Suite validated and saved.').wait_for()
            page.reload();page.get_by_role('button',name='Release suite · operator').click()
            page.locator('#journey-select').select_option('2')
            assert page.locator('#journey-name').input_value()=='Check 3'
            page.screenshot(path=tmp_path / f'suite-operator-{width}.png')
            page.get_by_role('button',name='Settings',exact=True).click()
            page.locator('#client').fill('2');page.get_by_role('button',name='Add client to project').click()
            page.get_by_role('button',name='Run test').click()
            page.get_by_role('button',name='Approve for clients').wait_for(timeout=30000)
            assert page.locator('#results img').count()==3
            page.get_by_role('button',name='Approve for clients').click()
            page.get_by_text('Shared with assigned clients').wait_for()
            client=browser.new_page(viewport={'width':width,'height':844})
            client.goto(base+'/testpilot-ai/qa-projects.html');client.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[1]);client.reload()
            client.get_by_role('button',name='Release suite · client').click()
            client.get_by_text('Check 3',exact=False).wait_for()
            assert client.locator('#results img').count()==3
            assert client.get_by_role('button',name='Run test').count()==0
            assert client.evaluate('document.documentElement.scrollWidth <= innerWidth')
            client.screenshot(path=tmp_path / f'suite-client-{width}.png')
            browser.close()
    finally:
        process.terminate();process.wait(timeout=10)
