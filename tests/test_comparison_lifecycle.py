import json


def test_worker_lifecycle_reports_timeout_without_private_content(tmp_path, monkeypatch):
    from release_qa import omniflow_demo
    class Process:
        exitcode=-9
        def start(self): pass
        def join(self, timeout=None): pass
        def is_alive(self): return True
        def kill(self): pass
    class Context:
        def Process(self, **kwargs): return Process()
    events=iter([4,6])
    monkeypatch.setattr(omniflow_demo,'boundary_verified',lambda:True)
    monkeypatch.setattr(omniflow_demo,'_pid_limit_events',lambda:next(events))
    monkeypatch.setattr(omniflow_demo.multiprocessing,'get_context',lambda _:Context())
    omniflow_demo.run_suite(tmp_path,omniflow_demo.demo_plan()['journeys'])
    result=json.loads((tmp_path/'lifecycle.json').read_text())
    assert result == {'exit_category':'TIMED_OUT','result_state':'MISSING','pids_event_delta':2}
    assert json.loads((tmp_path/'slack.json').read_text())['text'].startswith('BLOCKED')


def test_comparison_workflow_is_limited_to_two_isolated_cases():
    from pathlib import Path
    import yaml
    root=Path(__file__).resolve().parents[1]
    data=yaml.safe_load((root/'.github/workflows/omniflow-private-ui-ci.yml').read_text())
    assert data['permissions']=={'contents':'read'}
    script='\n'.join(step.get('run','') for job in data['jobs'].values() for step in job['steps'])
    assert '--network none' in script and '--pids-limit 128' in script
    assert '/app/comparison.py' in script and 'open' in script and 'closed' in script
    assert 'verify_omniflow_ci_boundary.py' in script
    assert 'GROQ_API_KEY' not in script and 'secrets.' not in script


def test_comparison_closes_ui_before_trigger_only_in_closed_case():
    from release_qa.omniflow_comparison import trigger_in_order
    events=[]
    trigger_in_order('closed',lambda:events.append('closed'),lambda:events.append('trigger'))
    assert events == ['closed','trigger']
    events.clear()
    trigger_in_order('open',lambda:events.append('closed'),lambda:events.append('trigger'))
    assert events == ['trigger']
    import pytest
    with pytest.raises(ValueError):trigger_in_order('invalid',lambda:None,lambda:None)


def test_comparison_artifact_validator_rejects_unexpected_fields(tmp_path):
    import os, subprocess, yaml
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    data=yaml.safe_load((root/'.github/workflows/omniflow-private-ui-ci.yml').read_text())
    run=next(s['run'] for s in data['jobs']['comparison']['steps'] if s.get('name')=='Validate safe comparison')
    rows=[{'mode':mode,'status':'READY','diagnostic':'NONE','report_verified':True,
           'exit_category':'EXIT_ZERO','result_state':'VALID','pids_event_delta':0} for mode in ('open','closed')]
    log=tmp_path/'comparison.log'
    def write(): log.write_text('\n'.join('COMPARISON: '+json.dumps(row) for row in rows))
    env={**os.environ,'RUNNER_TEMP':str(tmp_path)}
    write();assert subprocess.run(['bash','-c',run],env=env,capture_output=True,timeout=10).returncode==0
    rows[0]['private']='dummy-value';write()
    assert subprocess.run(['bash','-c',run],env=env,capture_output=True,timeout=10).returncode!=0


def test_comparison_review_rejects_unexpected_evidence_fields():
    from release_qa.omniflow_comparison import valid_comparison_report
    from release_qa.omniflow_demo import temporary_session_plan
    rows=[{'name':j['name'],'outcome':'PASS','reason':'ASSERTIONS_PASSED','attempts':1,'elapsed_ms':1} for j in temporary_session_plan()['journeys']]
    report={'build_id':'a'*32,'journeys':rows}
    assert valid_comparison_report(report)
    rows[0]['raw_error']='dummy-private'
    assert not valid_comparison_report(report)


def test_comparison_ui_cases_with_test_only_fake_worker(tmp_path, monkeypatch, capsys):
    import os, socket, subprocess, sys, time
    import httpx, pytest
    pytest.importorskip('playwright.sync_api')
    from playwright.sync_api import BrowserType
    from release_qa import omniflow_comparison, omniflow_isolation
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: sock.bind(('127.0.0.1',8765))
        except OSError: pytest.skip('Fixed rehearsal port already in use')
    script=tmp_path/'fake_server.py'
    script.write_text('''import json, uvicorn\nfrom api import qa_projects\nqa_projects.omniflow_demo.boundary_verified=lambda: True\ndef fake(stage, journeys):\n checks=[]\n for i,j in enumerate(journeys):\n  proof=str(i)+"-flow.png"\n  (stage/proof).write_bytes(b"\\x89PNG\\r\\n\\x1a\\n")\n  checks.append({"journey":j["name"],"passed":True,"proof":proof,"attempt":1,"elapsed_ms":1})\n (stage/"lifecycle.json").write_text(json.dumps({"exit_category":"EXIT_ZERO","result_state":"VALID","pids_event_delta":0}))\n (stage/"slack.json").write_text(json.dumps({"text":"PASS · synthetic demo","checks":checks}))\nqa_projects.omniflow_demo.run_suite=fake\nuvicorn.run("api.main:app",host="127.0.0.1",port=8765,log_level="critical")\n''')
    launch=BrowserType.launch
    monkeypatch.setattr(BrowserType,'launch',lambda self,**kw:launch(self,executable_path='/usr/bin/chromium',**kw))
    monkeypatch.setattr(omniflow_isolation,'independent_boundary_check',lambda:True)
    monkeypatch.setattr(omniflow_comparison,'_no_browser_processes',lambda:True)
    for case in ('open','closed','review_failure'):
        mode='closed' if case=='review_failure' else case
        env=dict(os.environ,RELEASE_QA_HOME=str(tmp_path/case/'runs'),RELEASE_QA_OPERATOR_IDS='1',DATABASE_URL=f'sqlite:///{tmp_path}/{case}.db',PYTHONPATH='.:src')
        env.pop('TESTING',None)
        proc=subprocess.Popen([sys.executable,str(script)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    if httpx.get('http://127.0.0.1:8765/docs').status_code==200: break
                except httpx.ConnectError: time.sleep(.1)
            if case=='review_failure':
                def fail_review(_): raise RuntimeError('dummy-private-review-error')
                monkeypatch.setattr(omniflow_comparison,'valid_comparison_report',fail_review)
                with pytest.raises(RuntimeError):
                    omniflow_comparison.run_case(mode,tmp_path/case/'runs')
            else:
                omniflow_comparison.run_case(mode,tmp_path/case/'runs')
            text=capsys.readouterr().out
            assert 'WORKER_LIFECYCLE:' in text and '"mode": "'+mode+'"' in text
            if case=='review_failure':
                assert 'dummy-private-review-error' not in text and 'COMPARISON:' not in text
            else:
                assert '"report_verified": true' in text
        finally:
            proc.terminate();proc.wait(timeout=10)
