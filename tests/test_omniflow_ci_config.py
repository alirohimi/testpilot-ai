from pathlib import Path


def test_ci_is_scoped_read_only_and_runs_isolated_synthetic_rehearsal():
    root=Path(__file__).resolve().parents[1]
    workflow=root/'.github/workflows/omniflow-offline-ci.yml'
    assert workflow.is_file()
    text=workflow.read_text()
    assert 'codex/omniflow-offline-ci' in text
    assert 'contents: read' in text and 'persist-credentials: false' in text
    assert 'f39bd174c80c27d46e6905a50ed442d11470cec7' in text
    assert '--network none' in text and '--cap-drop ALL' in text
    assert 'verify_omniflow_ci_boundary.py' in text
    assert 'APPROVE' in text and 'Published local client report:' in text
    assert 'secrets.' not in text and 'push: true' not in text
