import json


def test_ui_timeout_diagnostics_are_allowlisted_and_do_not_expose_fields(tmp_path):
    from release_qa.omniflow_ui_demo import safe_run_diagnostic
    project='a'*32; run='b'*32
    stage=tmp_path/'projects'/project/run; stage.mkdir(parents=True)
    (stage/'result.json').write_text(json.dumps({'diagnostic':'CLICK','error':'dummy-private-value'}))
    assert safe_run_diagnostic([{'id':run,'status':'BLOCKED'}],tmp_path,project) == 'BLOCKED:CLICK'
    assert safe_run_diagnostic([{'id':run,'status':'RUNNING'}],tmp_path,project) == 'RUNNING'
    assert safe_run_diagnostic([{'id':'../../other','status':'BLOCKED'}],tmp_path,project) == 'UNAVAILABLE'
    assert safe_run_diagnostic([{'id':run,'status':'dummy-private-value'}],tmp_path,project) == 'UNAVAILABLE'
    (stage/'result.json').write_text(json.dumps({'diagnostic':'dummy-private-value'}))
    assert safe_run_diagnostic([{'id':run,'status':'BLOCKED'}],tmp_path,project) == 'BLOCKED:WORKER_UNAVAILABLE'
