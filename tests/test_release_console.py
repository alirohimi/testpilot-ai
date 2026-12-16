from types import SimpleNamespace

from api.auth import get_current_user
from api.main import app


def test_access_and_config(client, monkeypatch, tmp_path):
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    assert client.get("/release-qa/config").status_code in (401, 403)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=2, email="other@example.test"
    )
    try:
        assert client.get("/release-qa/config").status_code == 403
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            id=1, email="operator@example.test"
        )
        config = {"project": "Studio", "scenario": "repeat", "retry_limit": 0}
        assert client.put("/release-qa/config", json=config).status_code == 200
        assert client.get("/release-qa/config").json() == {
            **config,
            "booking_time": "14:00",
        }
        assert (
            client.put(
                "/release-qa/config", json={**config, "retry_limit": 2}
            ).status_code
            == 422
        )
        assert (
            client.get("/release-qa/runs/bad/evidence/config.json").status_code != 200
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_runs_are_deduplicated_and_private(client, monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1,2")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=1, email="one@example.test"
    )
    try:
        build = "a" * 32
        for _ in range(2):
            assert (
                client.post("/release-qa/runs", json={"id": build}).status_code == 202
            )
        for _ in range(100):
            result = client.get("/release-qa/runs/" + build).json()
            if result["status"] != "RUNNING":
                break
            time.sleep(0.1)
        assert result["status"] == "PASS"
        assert len(client.get("/release-qa/runs").json()) == 1
        proof = result["report"]["checks"][0]["proof"]
        assert client.get(
            f"/release-qa/runs/{build}/evidence/{proof}"
        ).content.startswith(b"\x89PNG")
        assert (
            client.get(f"/release-qa/runs/{build}/evidence/config.json").status_code
            == 404
        )
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            id=2, email="two@example.test"
        )
        assert client.get("/release-qa/runs/" + build).status_code == 404
        assert (
            client.get(f"/release-qa/runs/{build}/evidence/{proof}").status_code == 404
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_retry_disabled_needs_review(client, monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=1, email="one@example.test"
    )
    try:
        client.put(
            "/release-qa/config",
            json={"project": "Studio", "scenario": "repeat", "retry_limit": 0},
        )
        build = "b" * 32
        client.post("/release-qa/runs", json={"id": build})
        for _ in range(100):
            result = client.get("/release-qa/runs/" + build).json()
            if result["status"] != "RUNNING":
                break
            time.sleep(0.1)
        assert result["status"] == "NEEDS REVIEW"
        assert len(result["report"]["checks"]) == 3
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_client_can_only_view_explicitly_shared_synthetic_run(
    client, monkeypatch, tmp_path
):
    import json

    from api.release_console import home

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    owner = SimpleNamespace(id=1, email="owner@example.test")
    recipient = SimpleNamespace(id=2, email="client@example.test")
    app.dependency_overrides[get_current_user] = lambda: owner
    try:
        build = "c" * 32
        stage = home(owner) / "runs" / build
        stage.mkdir(parents=True)
        (stage / "config.json").write_text(
            json.dumps({"project": "Demo", "scenario": "normal", "retry_limit": 1})
        )
        (stage / "slack.json").write_text(
            json.dumps(
                {
                    "text": "PASS · staging · demo",
                    "checks": [
                        {
                            "journey": "login",
                            "expected": "Welcome demo",
                            "actual": "Welcome demo",
                            "passed": True,
                            "proof": "0-login.png",
                        }
                    ],
                }
            )
        )
        (stage / "0-login.png").write_bytes(b"\x89PNG demo")
        from release_qa import DEMO

        (stage / "index.html").write_bytes(DEMO.read_bytes())
        app.dependency_overrides[get_current_user] = lambda: recipient
        assert client.get(f"/release-qa/shared/1/{build}").status_code == 404
        assert client.get("/release-qa/config").status_code == 403
        app.dependency_overrides[get_current_user] = lambda: owner
        assert (
            client.put(
                f"/release-qa/runs/{build}/share", json={"client_id": 2}
            ).status_code
            == 200
        )
        app.dependency_overrides[get_current_user] = lambda: recipient
        assert client.get(f"/release-qa/shared/1/{build}").status_code == 200
        assert (
            client.get(f"/release-qa/shared/1/{build}/evidence/0-login.png").status_code
            == 200
        )
        assert (
            client.get(f"/release-qa/shared/1/{build}/evidence/config.json").status_code
            == 404
        )
        assert client.post("/release-qa/runs", json={"id": "a" * 32}).status_code == 403
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
            id=3, email="other@example.test"
        )
        assert client.get(f"/release-qa/shared/1/{build}").status_code == 404
        assert (
            client.get(f"/release-qa/shared/1/{build}/evidence/0-login.png").status_code
            == 404
        )
        app.dependency_overrides[get_current_user] = lambda: owner
        assert client.delete(f"/release-qa/runs/{build}/share/2").status_code == 200
        app.dependency_overrides[get_current_user] = lambda: recipient
        assert client.get(f"/release-qa/shared/1/{build}").status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_demo_booking_time_configuration(client, monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=1, email="one@example.test"
    )
    try:
        config = {
            "project": "Studio",
            "scenario": "normal",
            "retry_limit": 1,
            "booking_time": "09:00",
        }
        assert client.put("/release-qa/config", json=config).status_code == 200
        assert client.get("/release-qa/config").json()["booking_time"] == "09:00"
        assert (
            client.put(
                "/release-qa/config", json={**config, "booking_time": "17:00"}
            ).status_code
            == 422
        )
        build = "d" * 32
        assert client.post("/release-qa/runs", json={"id": build}).status_code == 202
        for _ in range(100):
            result = client.get("/release-qa/runs/" + build).json()
            if result["status"] != "RUNNING":
                break
            time.sleep(0.1)
        assert result["status"] == "PASS"
        assert result["report"]["checks"][1]["actual"] == "Reserved 09:00"
    finally:
        app.dependency_overrides.pop(get_current_user, None)
