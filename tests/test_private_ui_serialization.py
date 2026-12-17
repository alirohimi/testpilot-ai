import pytest


def test_worker_runs_only_after_ui_closes_and_review_reopens():
    from release_qa.omniflow_ui_demo import run_with_ui_closed
    events = []
    def step(name, value=None):
        def call(*args):
            events.append((name, *args))
            return value
        return call
    result = run_with_ui_closed(step('close'), step('trigger', 'run-id'),
                                step('wait', 'READY'), step('reopen'))
    assert result == 'run-id'
    assert events == [('close',), ('trigger',), ('wait', 'run-id'), ('reopen',)]


def test_worker_failure_does_not_reopen_for_review():
    from release_qa.omniflow_ui_demo import run_with_ui_closed
    events = []
    def wait(_):
        events.append('wait')
        raise RuntimeError('blocked')
    with pytest.raises(RuntimeError, match='blocked'):
        run_with_ui_closed(lambda: events.append('close'), lambda: 'run-id', wait,
                           lambda: events.append('reopen'))
    assert events == ['close', 'wait']


def test_ci_enables_complete_rehearsal_on_dedicated_branch():
    from pathlib import Path
    import yaml
    workflow = yaml.safe_load((Path(__file__).resolve().parents[1]/'.github/workflows/omniflow-private-ui-ci.yml').read_text())
    assert workflow['jobs']['ui-rehearsal'].get('if') != '${{ false }}'
    assert 'Run triggered via authenticated local API with UI browser closed' in (Path(__file__).resolve().parents[1]/'release_qa/omniflow_ui_demo.py').read_text()
