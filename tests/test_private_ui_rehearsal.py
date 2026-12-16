import pytest


def test_private_rehearsal_requires_human_approval_and_checks_results():
    from release_qa.omniflow_ui_demo import require_review, valid_client_report
    with pytest.raises(RuntimeError, match='review'):
        require_review(lambda _: False, {'journeys': []})
    require_review(lambda _: True, {'journeys': []})
    report={'build_id':'dummy','journeys':[{'name':name,'outcome':'PASS','reason':'ASSERTIONS_PASSED','attempts':1,'elapsed_ms':10} for name in ('A','B','C')]}
    assert valid_client_report(report)
    report['journeys'][0]['raw_error']='synthetic private text'
    assert not valid_client_report(report)


def test_private_rehearsal_pins_each_expected_plan():
    import copy
    from release_qa.omniflow_demo import expense_activity_plan, temporary_session_plan
    from release_qa.omniflow_ui_demo import approved_plan_matches
    assert approved_plan_matches(0,temporary_session_plan())
    expense=expense_activity_plan()
    assert approved_plan_matches(1,expense)
    failure=copy.deepcopy(expense)
    failure['journeys'][2]['steps'][-1]['value']='2 total'
    failure['journeys'][2]['safe_retry']=True
    assert approved_plan_matches(2,failure)
    assert not approved_plan_matches(0,expense)
    failure['journeys'][0]['steps'].append({'action':'click','target':'Delete'})
    assert not approved_plan_matches(2,failure)


def test_private_image_contains_ui_and_keeps_network_disabled():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    docker=(root/'Dockerfile.omniflow-rehearsal').read_text()
    ignore=(root/'Dockerfile.omniflow-rehearsal.dockerignore').read_text()
    assert 'COPY --chmod=0555 web/ui/ /app/web/ui/' in docker
    assert 'scripts/omniflow_private_ui_entrypoint.py' in docker
    assert '!web/ui/**' in ignore
    assert 'network_mode: none' in (root/'compose.omniflow-rehearsal.yml').read_text()


def test_full_ui_harness_with_test_only_fake_worker(tmp_path, monkeypatch, capsys):
    import os, socket, subprocess, sys, time
    import httpx
    pytest.importorskip('playwright.sync_api')
    from playwright.sync_api import BrowserType
    from release_qa import omniflow_isolation, omniflow_ui_demo
    with socket.socket() as sock:
        try: sock.bind(('127.0.0.1',8765))
        except OSError: pytest.skip('Fixed rehearsal port already in use')
    script=tmp_path/'fake_server.py'
    script.write_text('''import json, uvicorn\nfrom api import qa_projects\nqa_projects.omniflow_demo.boundary_verified=lambda: True\ndef fake(stage, journeys):\n checks=[]\n for j in journeys:\n  bad=j["steps"][-1]["value"]=="2 total"\n  for attempt in ([1,2] if bad and j["safe_retry"] else [1]):\n   proof=str(len(checks))+"-flow.png"\n   (stage/proof).write_bytes(b"\\x89PNG\\r\\n\\x1a\\n")\n   checks.append({"journey":j["name"],"passed":not bad,"proof":proof,"attempt":attempt,"elapsed_ms":1})\n # Retry must follow all first attempts in the real runner.\n checks.sort(key=lambda row:row["attempt"])\n for i,row in enumerate(checks):\n  row["proof"]=str(i)+"-flow.png"\n  (stage/row["proof"]).write_bytes(b"\\x89PNG\\r\\n\\x1a\\n")\n status="REPRODUCIBLE FAILURE" if len(checks)==4 else "PASS"\n (stage/"slack.json").write_text(json.dumps({"text":status+" · synthetic demo","checks":checks}))\nqa_projects.omniflow_demo.run_suite=fake\nuvicorn.run("api.main:app",host="127.0.0.1",port=8765,log_level="critical")\n''')
    env=dict(os.environ,RELEASE_QA_HOME=str(tmp_path/'runs'),RELEASE_QA_OPERATOR_IDS='1',DATABASE_URL=f'sqlite:///{tmp_path}/app.db',PYTHONPATH='.:src')
    env.pop('TESTING',None)
    proc=subprocess.Popen([sys.executable,str(script)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    launch=BrowserType.launch
    def local_launch(self, **kwargs): return launch(self,executable_path='/usr/bin/chromium',**kwargs)
    monkeypatch.setattr(BrowserType,'launch',local_launch)
    monkeypatch.setattr(omniflow_isolation,'independent_boundary_check',lambda:True)
    monkeypatch.setattr(omniflow_ui_demo,'_review',lambda _:True)
    try:
        for _ in range(100):
            try:
                if httpx.get('http://127.0.0.1:8765/docs').status_code==200: break
            except httpx.ConnectError: time.sleep(.1)
        omniflow_ui_demo.run_ui_rehearsal()
        assert capsys.readouterr().out.count('Published synthetic client report:') == 3
    finally:
        proc.terminate();proc.wait(timeout=10)
