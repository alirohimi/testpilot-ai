"""No-code synthetic planner rehearsal in a real local browser."""
import os, socket, subprocess, sys, time
import httpx
import pytest
playwright = pytest.importorskip('playwright.sync_api')

@pytest.mark.parametrize('width', [390, 1440])
def test_agent_plan_review_and_published_failure(tmp_path, width):
    sock=socket.socket();sock.bind(('127.0.0.1',0));port=sock.getsockname()[1];sock.close()
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ, RELEASE_QA_HOME=str(tmp_path/'data'), RELEASE_QA_OPERATOR_IDS='1', DATABASE_URL=f'sqlite:///{tmp_path}/app.db', PYTHONPATH='.:src');env.pop('TESTING',None)
    env.pop('TESTPILOT_ENABLE_REAL_PLANNER',None);env.pop('OPENAI_API_KEY',None)
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','api.main:app','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                if httpx.get(base+'/docs').status_code==200: break
            except httpx.ConnectError: time.sleep(.1)
        tokens=[]
        for who in ('operator','client'):
            response=httpx.post(base+'/api/v1/auth/register',json={'email':who+'@example.test','password':'password123'})
            assert response.status_code==200
            tokens.append(response.json()['access_token'])
        with playwright.sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path='/usr/bin/chromium')
            page=browser.new_page(viewport={'width':width,'height':844})
            page.goto(base+'/testpilot-ai/qa-projects.html');page.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[0]);page.reload()
            page.locator('#name').fill('Agent rehearsal');page.locator('#project-mode').select_option('restricted_fixture');page.get_by_role('button',name='Create project').click()
            page.get_by_text('Restricted demo').wait_for()
            page.locator('#agent-brief').select_option('booking form checks')
            page.get_by_role('button',name='Propose test plan').click()
            page.get_by_text('Fixture planner used the selected synthetic brief.',exact=False).wait_for()
            page.locator('#journey-select').select_option('2')
            assert page.locator('#journey-name').input_value() == 'Enter another name'
            page.get_by_role('button',name='Validate and save suite').click()
            page.get_by_text('Suite validated and saved.').wait_for()
            page.get_by_role('button',name='Settings',exact=True).click()
            page.locator('#agent-brief').select_option('booking submission checks')
            page.get_by_role('button',name='Propose test plan').click()
            page.get_by_text('Fixture planner used the selected synthetic brief.',exact=False).wait_for()
            assert page.locator('#journey-name').input_value() == 'Open booking'
            assert page.get_by_role('button',name='Run test').is_disabled()
            page.get_by_role('button',name='Validate and save suite').click()
            page.get_by_text('Suite validated and saved.').wait_for()
            assert page.locator('#agent-plan-summary section').count()==3
            assert 'Booking confirmed' in page.locator('#agent-plan-summary').inner_text()
            page.get_by_role('button',name='Approve saved test plan').click()
            page.get_by_text('Saved plan approved.',exact=False).wait_for()
            page.get_by_text('Review generated scripts').click()
            assert page.locator('#agent-script-list pre').count()==3
            assert all('expect(' in text for text in page.locator('#agent-script-list pre').all_text_contents())
            page.screenshot(path=tmp_path/f'agent-plan-{width}.png')
            page.get_by_role('button',name='Settings',exact=True).click()
            page.locator('#agent-provider').select_option('openai')
            page.get_by_role('button',name='Propose test plan').click()
            page.get_by_text('Planner unavailable, disabled, or response rejected.',exact=False).wait_for()
            assert page.get_by_role('button',name='Run test').is_disabled()
            page.get_by_role('button',name='Steps',exact=True).click()
            assert page.get_by_role('button',name='Approve saved test plan').is_disabled()
            page.get_by_role('button',name='Settings',exact=True).click()
            page.locator('#agent-provider').select_option('fixture')
            page.get_by_role('button',name='Propose test plan').click()
            page.get_by_text('Fixture planner used the selected synthetic brief.',exact=False).wait_for()
            page.get_by_role('button',name='Validate and save suite').click()
            page.get_by_text('Suite validated and saved.').wait_for()
            page.get_by_role('button',name='Approve saved test plan').click()
            page.get_by_text('Saved plan approved.',exact=False).wait_for()
            page.locator('#journey-select').select_option('0')
            page.locator('#safe-retry').check()
            page.locator('[data-step-card="1"]').click()
            page.get_by_label('Value 2').fill('Not present')
            page.get_by_role('button',name='Done',exact=True).click()
            assert page.get_by_role('button',name='Run test').is_disabled()
            page.get_by_role('button',name='Validate and save suite').click()
            page.get_by_text('Suite validated and saved.').wait_for()
            assert page.get_by_role('button',name='Run test').is_disabled()
            page.get_by_role('button',name='Approve saved test plan').click()
            page.get_by_text('Saved plan approved.',exact=False).wait_for()
            page.get_by_role('button',name='Settings',exact=True).click()
            page.locator('#client').fill('2');page.get_by_role('button',name='Add client to project').click()
            page.get_by_role('button',name='Run test').click()
            page.get_by_role('button',name='Review report').wait_for(timeout=30000)
            page.get_by_role('button',name='Review report').click()
            page.get_by_text('REPRODUCIBLE_FAILURE',exact=False).wait_for()
            page.get_by_role('button',name='Record review').click()
            page.get_by_role('button',name='Publish report').click()
            page.locator('#notice').get_by_text('Published to assigned clients.').wait_for()
            client=browser.new_page(viewport={'width':width,'height':844})
            client.goto(base+'/testpilot-ai/qa-projects.html');client.evaluate('(t)=>localStorage.setItem("tp_token",t)',tokens[1]);client.reload()
            client.get_by_role('button',name='Agent rehearsal · client').click()
            client.get_by_text('REPRODUCIBLE_FAILURE',exact=False).wait_for()
            assert client.get_by_text('Attempts 2',exact=False).count()==1
            assert client.locator('#results img').count()==0
            assert client.locator('#agent-script-list').is_hidden()
            assert client.get_by_role('button',name='Publish report').count()==0
            assert client.evaluate('document.documentElement.scrollWidth <= innerWidth')
            client.screenshot(path=tmp_path/f'agent-client-{width}.png')
            browser.close()
    finally:
        proc.terminate();proc.wait(timeout=10)
