import json
import pytest


def test_zombie_browser_does_not_block_but_live_or_unreadable_does(tmp_path, monkeypatch):
    from release_qa import omniflow_comparison as comparison
    real_path=comparison.Path
    monkeypatch.setattr(comparison,'Path',lambda value:tmp_path if str(value)=='/proc' else real_path(value))
    process=tmp_path/'100';process.mkdir()
    (process/'comm').write_text('chrome\n')
    (process/'stat').write_text('100 (chrome) Z 1 1 1\n')
    assert comparison._no_browser_processes() is True
    (process/'stat').write_text('100 (chrome) S 1 1 1\n')
    assert comparison._no_browser_processes() is False
    (process/'stat').write_text('malformed private data')
    assert comparison._no_browser_processes() is False
    (process/'comm').write_text('python\n')
    assert comparison._no_browser_processes() is True


def test_worker_evidence_is_fixed_and_bounded(capsys):
    from release_qa.omniflow_comparison import emit_worker_evidence
    lifecycle={'exit_category':'EXIT_ZERO','result_state':'VALID','pids_event_delta':0}
    emit_worker_evidence('closed','READY','NONE',lifecycle)
    output=capsys.readouterr().out
    assert json.loads(output.removeprefix('WORKER_LIFECYCLE: ')) == {'mode':'closed','status':'READY','diagnostic':'NONE',**lifecycle}
    with pytest.raises(ValueError): emit_worker_evidence('closed','READY','dummy-private',lifecycle)
    with pytest.raises(ValueError): emit_worker_evidence('closed','READY','NONE',{**lifecycle,'raw':'dummy-private'})
