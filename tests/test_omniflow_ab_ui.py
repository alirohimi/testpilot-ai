import os
import socket
import subprocess
import sys
import time
import httpx
import pytest

playwright=pytest.importorskip('playwright.sync_api')


def test_two_simulated_briefs_are_reviewed_and_approved_in_mobile_ui(tmp_path):
    sock=socket.socket(); sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]; sock.close()
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ,RELEASE_QA_HOME=str(tmp_path/'data'),RELEASE_QA_OPERATOR_IDS='1',DATABASE_URL=f'sqlite:///{tmp_path}/app.db',PYTHONPATH='.:src')
    env.pop('TESTING',None)
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','api.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                if httpx.get(base+'/docs').status_code==200: break
            except httpx.ConnectError: time.sleep(.1)
        token=httpx.post(base+'/api/v1/auth/register',json={'email':'operator@example.test','password':'synthetic-test-password'}).json()['access_token']
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path='/usr/bin/chromium')
            page=browser.new_page(viewport={'width':390,'height':844})
            page.goto(base+'/testpilot-ai/qa-projects.html');page.evaluate('(t)=>localStorage.setItem("tp_token",t)',token);page.reload()
            page.locator('#name').fill('AB rehearsal');page.locator('#project-mode').select_option('omniflow_fixture')
            page.get_by_role('button',name='Create project').click()
            page.get_by_role('button',name='Settings',exact=True).click()
            briefs=['Verify I can start a temporary session.','Add a MYR 12.50 expense for Synthetic Cafe and verify it appears in Activity.']
            summaries=[]
            for brief in briefs:
                page.locator('#agent-brief').select_option(brief)
                page.get_by_role('button',name='Propose test plan').click()
                page.get_by_text('Fixture planner used the selected synthetic brief.',exact=False).wait_for()
                assert page.get_by_role('button',name='Run test').is_disabled()
                page.get_by_role('button',name='Validate and save suite').click()
                page.get_by_text('Suite validated and saved.').wait_for()
                summaries.append(page.locator('#agent-plan-summary').inner_text())
                page.get_by_role('button',name='Approve saved test plan').click()
                page.get_by_text('Saved plan approved.',exact=False).wait_for()
                page.get_by_role('button',name='Settings',exact=True).click()
            assert summaries[0] != summaries[1]
            assert '0 total' in summaries[0] and 'Synthetic Cafe' in summaries[1]
            assert page.get_by_role('button',name='Run test').is_disabled()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            browser.close()
    finally:
        proc.terminate();proc.wait(timeout=10)
