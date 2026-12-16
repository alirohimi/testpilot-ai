from types import SimpleNamespace

from api.auth import get_current_user
from api.main import app


def test_two_distinct_project_flows(client, monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    flows = [
        [
            {"action": "open", "value": "/booking"},
            {"action": "fill", "target": "Name", "value": "Demo"},
            {"action": "click", "target": "Book"},
            {"action": "verify", "value": "Booking confirmed"},
        ],
        [
            {"action": "open", "value": "/support"},
            {"action": "fill", "target": "Issue", "value": "Demo issue"},
            {"action": "click", "target": "Send request"},
            {"action": "verify", "value": "Request received"},
        ],
    ]
    try:
        for i, steps in enumerate(flows):
            project = client.post(
                "/release-qa/projects", json={"name": f"Project {i}"}
            ).json()["id"]
            assert (
                client.put(
                    f"/release-qa/projects/{project}/flow", json={"steps": steps}
                ).status_code
                == 200
            )
            assert (
                client.get(f"/release-qa/projects/{project}/flow").json()["steps"]
                == steps
            )
            assert (
                client.post(f"/release-qa/projects/{project}/runs").status_code == 200
            )
            for _ in range(150):
                result = client.get(f"/release-qa/projects/{project}/results").json()[0]
                if result["status"] != "RUNNING":
                    break
                time.sleep(0.1)
            assert result["status"] == "PASS"
            assert len(result["checks"]) == 1
            assert client.get(
                f'/release-qa/projects/{project}/runs/{result["id"]}/evidence/{result["checks"][0]["proof"]}'
            ).content.startswith(b"\x89PNG")
        assert (
            client.put(
                f"/release-qa/projects/{project}/flow",
                json={"steps": [{"action": "open", "value": "https://example.com"}]},
            ).status_code
            == 422
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_flow_assertion_failure_and_client_access(client, monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post("/release-qa/projects", json={"name": "Demo"}).json()[
            "id"
        ]
        client.put(f"/release-qa/projects/{project}/clients/2")
        steps = [
            {"action": "open", "value": "/support"},
            {"action": "verify", "value": "not present"},
        ]
        assert (
            client.put(
                f"/release-qa/projects/{project}/flow", json={"steps": steps}
            ).status_code
            == 200
        )
        run_id = client.post(f"/release-qa/projects/{project}/runs").json()["id"]
        for _ in range(100):
            results = client.get(f"/release-qa/projects/{project}/results").json()
            if results and results[0]["status"] != "RUNNING":
                break
            time.sleep(0.1)
        assert results[0]["status"] == "NEEDS REVIEW"
        evidence = f"/release-qa/projects/{project}/runs/{run_id}/evidence/0-flow.png"
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(evidence).status_code == 404
        assert client.get(f"/release-qa/projects/{project}/flow").status_code == 403
        assert (
            client.put(
                f"/release-qa/projects/{project}/runs/{run_id}/approve"
            ).status_code
            == 403
        )
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        assert (
            client.put(
                f"/release-qa/projects/{project}/runs/{run_id}/approve"
            ).status_code
            == 200
        )
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(evidence).content.startswith(b"\x89PNG")
        assert (
            client.get(evidence.replace("0-flow.png", "flow.json")).status_code == 404
        )
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=3)
        assert client.get(evidence).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_disallows_external_routes_and_client_flow_edits(client, monkeypatch, tmp_path):
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post("/release-qa/projects", json={"name": "Demo"}).json()[
            "id"
        ]
        client.put(f"/release-qa/projects/{project}/clients/2")
        path = f"/release-qa/projects/{project}/flow"
        for target in (
            "https://example.com",
            "http://127.0.0.1",
            "http://169.254.169.254",
            "/admin",
            "//evil.test",
        ):
            assert (
                client.put(
                    path,
                    json={
                        "steps": [
                            {"action": "open", "value": target},
                            {"action": "verify", "value": "Ready"},
                        ]
                    },
                ).status_code
                == 422
            )
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(path).status_code == 403
        assert (
            client.put(
                path,
                json={
                    "steps": [
                        {"action": "open", "value": "/support"},
                        {"action": "verify", "value": "Ready"},
                    ]
                },
            ).status_code
            == 403
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)
