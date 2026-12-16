import importlib
import pytest


def runtime():
    try:
        return importlib.import_module('release_qa.omniflow_rehearsal')
    except ModuleNotFoundError:
        pytest.fail('OmniFlow rehearsal orchestration is missing')


def test_review_is_required_before_publication():
    m = runtime()
    class Response:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return self.data
    class Client:
        def __init__(self): self.puts=[]
        def get(self, url): return Response({'build_id':'dummy','journeys':[]})
        def put(self, url): self.puts.append(url); return Response({'build_id':'dummy','journeys':[]})
    client=Client()
    with pytest.raises(RuntimeError, match='review'):
        m.review_and_publish(client, '/project', 'run', lambda report: False)
    assert client.puts == []
    m.review_and_publish(client, '/project', 'run', lambda report: True)
    assert client.puts == ['/project/restricted-review/run', '/project/runs/run/approve']


def test_rehearsal_rejects_wrong_outcome_or_attempt_count():
    m=runtime()
    rows=[{'outcome':'PASS','attempts':1} for _ in range(3)]
    assert m.expected_outcomes({'journeys':rows}, False)
    rows[0]['outcome']='NEEDS_REVIEW'
    assert not m.expected_outcomes({'journeys':rows}, False)
    rows[0]['outcome']='PASS'
    rows[2]={'outcome':'REPRODUCIBLE_FAILURE','attempts':2}
    assert m.expected_outcomes({'journeys':rows}, True)
    rows[2]['attempts']=1
    assert not m.expected_outcomes({'journeys':rows}, True)


def test_diagnostic_reports_only_an_allowlisted_phase(tmp_path):
    import json
    m=runtime()
    for phase in ('CONTEXT_NEW','CONTEXT_ROUTE','CONTEXT_ROUTE_WS','CONTEXT_NEW_PAGE','PAGE_SET_TIMEOUT'):
        (tmp_path/'result.json').write_text(json.dumps({'diagnostic':phase, 'secret':'dummy-secret'}))
        assert m.safe_diagnostic(tmp_path) == phase
    (tmp_path/'result.json').write_text(json.dumps({'diagnostic':'OPEN_PAGE', 'secret':'dummy-secret'}))
    assert m.safe_diagnostic(tmp_path) == 'OPEN_PAGE'
    (tmp_path/'result.json').write_text(json.dumps({'diagnostic':'dummy-secret'}))
    assert m.safe_diagnostic(tmp_path) == 'WORKER_UNAVAILABLE'
    (tmp_path/'result.json').write_text(json.dumps({'text':'PASS · synthetic demo'}))
    assert m.safe_diagnostic(tmp_path) == 'INCONSISTENT_EVIDENCE'
