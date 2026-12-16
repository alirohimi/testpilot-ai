import json

import pytest

pytest.importorskip("playwright")
from release_qa import deploy, run


@pytest.mark.parametrize(
    "scenario,status,count",
    [
        ("normal", "PASS", 3),
        ("intermittent", "INTERMITTENT", 4),
        ("repeat", "REPRODUCIBLE FAILURE", 4),
        ("missing", "NEEDS REVIEW", 3),
        ("blocked", "BLOCKED", 0),
    ],
)
def test_deploy_to_slack(tmp_path, scenario, status, count):
    stage = deploy(tmp_path, "build1", scenario)
    path = run(stage)
    report = json.loads(path.read_text())
    assert report["text"].startswith(status)
    assert len(report["checks"]) == count
    for check in report["checks"]:
        assert (stage / check["proof"]).read_bytes().startswith(b"\x89PNG")
    if count == 4:
        assert report["checks"][1]["triage"]
        assert report["checks"][-1]["journey"] == "booking"
    before = path.stat().st_mtime_ns
    assert run(stage) == path
    assert path.stat().st_mtime_ns == before


def test_budget_and_scope(tmp_path):
    with pytest.raises(ValueError):
        deploy(tmp_path, "../prod")
    stage = deploy(tmp_path, "slow")
    assert "BLOCKED" in run(stage, seconds=0).read_text()


def test_cli_requires_deployment(tmp_path, monkeypatch):
    from release_qa.__main__ import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["qa", "example", "--check-only"])
    with pytest.raises(SystemExit):
        main()
    assert not list(tmp_path.rglob("slack.json"))
    monkeypatch.setattr("sys.argv", ["qa", "example", "--deploy-only"])
    main()
    assert not list(tmp_path.rglob("slack.json"))
    monkeypatch.setattr("sys.argv", ["qa", "example", "--check-only"])
    main()
    assert "PASS" in (tmp_path / "qa-results/example/slack.json").read_text()
