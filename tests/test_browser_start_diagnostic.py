import json


def test_browser_start_reason_is_fixed_and_never_includes_exception_text():
    from release_qa.omniflow_demo import browser_start_reason
    assert browser_start_reason('private dummy: pthread_create: Resource temporarily unavailable', 0, 1) == 'PID_LIMIT_EVENT'
    assert browser_start_reason('private dummy: Executable doesn\'t exist', 0, 0) == 'EXECUTABLE_MISSING'
    assert browser_start_reason('private dummy: No usable sandbox', None, None) == 'SANDBOX'
    assert browser_start_reason('private dummy: something unexpected', None, None) == 'OTHER'


def test_ui_diagnostic_only_exposes_allowed_browser_reason(tmp_path):
    from release_qa.omniflow_ui_demo import safe_run_diagnostic
    project='a'*32; run='b'*32
    stage=tmp_path/'projects'/project/run; stage.mkdir(parents=True)
    result={'text':'BLOCKED · synthetic demo','diagnostic':'BROWSER_START','browser_reason':'PID_LIMIT_EVENT','private':'dummy-private'}
    (stage/'result.json').write_text(json.dumps(result))
    assert safe_run_diagnostic([{'id':run,'status':'BLOCKED'}],tmp_path,project) == 'BLOCKED:BROWSER_START:PID_LIMIT_EVENT'
    result['browser_reason']='dummy-private';(stage/'result.json').write_text(json.dumps(result))
    assert safe_run_diagnostic([{'id':run,'status':'BLOCKED'}],tmp_path,project) == 'BLOCKED:BROWSER_START:OTHER'
