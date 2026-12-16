from types import SimpleNamespace

from api.auth import get_current_user
from api.main import app


def test_project_authorization_and_journey_validation(client, monkeypatch, tmp_path):
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        response = client.post("/release-qa/projects", json={"name": "Studio"})
        assert response.status_code == 200
        project = response.json()["id"]
        assert (
            client.put(f"/release-qa/projects/{project}/clients/2").status_code == 200
        )
        path = f"/release-qa/projects/{project}/journey"
        journey = {
            "steps": ["login", "booking", "confirmation"],
            "booking_time": "09:00",
        }
        assert client.put(path, json=journey).status_code == 200
        assert client.get(path).json() == journey
        assert (
            client.put(
                path, json={**journey, "steps": ["login", "evil", "confirmation"]}
            ).status_code
            == 422
        )
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(path).status_code == 403
        assert client.put(path, json=journey).status_code == 403
        assert client.post(f"/release-qa/projects/{project}/runs").status_code == 403
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=3)
        assert client.get(f"/release-qa/projects/{project}/results").status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_approval_and_membership_enforced_for_evidence(client, monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post("/release-qa/projects", json={"name": "Demo"}).json()[
            "id"
        ]
        client.put(f"/release-qa/projects/{project}/clients/2")
        run_id = client.post(f"/release-qa/projects/{project}/runs").json()["id"]
        url = f"/release-qa/projects/{project}/runs/{run_id}/evidence/0-login.png"
        for _ in range(100):
            results = client.get(f"/release-qa/projects/{project}/results").json()
            if results and results[0]["status"] != "RUNNING":
                break
            time.sleep(0.1)
        assert results[0]["status"] == "PASS"
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(f"/release-qa/projects/{project}/results").json() == []
        assert client.get(url).status_code == 404
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        assert (
            client.put(
                f"/release-qa/projects/{project}/runs/{run_id}/approve"
            ).status_code
            == 200
        )
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert (
            client.get(f"/release-qa/projects/{project}/results").json()[0]["status"]
            == "PASS"
        )
        assert client.get(url).content.startswith(b"\x89PNG")
        assert client.get(url.replace("0-login.png", "journey.json")).status_code == 404
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=3)
        assert client.get(url).status_code == 404
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        client.delete(f"/release-qa/projects/{project}/clients/2")
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(url).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_operator_can_reorder_checks(client, monkeypatch, tmp_path):
    import time

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post(
            "/release-qa/projects", json={"name": "Reordered"}
        ).json()["id"]
        journey = {
            "steps": ["booking", "login", "confirmation"],
            "booking_time": "09:00",
        }
        assert (
            client.put(
                f"/release-qa/projects/{project}/journey", json=journey
            ).status_code
            == 200
        )
        client.post(f"/release-qa/projects/{project}/runs")
        for _ in range(100):
            report = client.get(f"/release-qa/projects/{project}/results").json()[0]
            if report["status"] != "RUNNING":
                break
            time.sleep(0.1)
        assert report["status"] == "PASS"
        assert [row["journey"] for row in report["checks"]] == journey["steps"]
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_private_client_invitation_is_single_use(client, monkeypatch, tmp_path):
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post("/release-qa/projects", json={"name": "Studio"}).json()[
            "id"
        ]
        token = client.post(f"/release-qa/projects/{project}/invitations").json()[
            "token"
        ]
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert (
            client.post(
                "/release-qa/projects/accept-invitation", json={"token": token}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/release-qa/projects/accept-invitation", json={"token": token}
            ).status_code
            == 404
        )
        assert client.get(f"/release-qa/projects/{project}/results").status_code == 200
        assert client.get(f"/release-qa/projects/{project}/journey").status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_bootstrap_denied_from_nonlocal_client(client, monkeypatch, tmp_path):
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.delenv("RELEASE_QA_OPERATOR_IDS", raising=False)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        assert client.post("/release-qa/projects/bootstrap").status_code == 403
        assert (
            client.post("/release-qa/projects", json={"name": "Demo"}).status_code
            == 403
        )
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_results_include_persisted_approval_state(client, monkeypatch, tmp_path):
    import time
    from types import SimpleNamespace
    from api.auth import get_current_user
    from api.main import app

    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path))
    monkeypatch.setenv("RELEASE_QA_OPERATOR_IDS", "1")
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post('/release-qa/projects', json={'name': 'Sharing'}).json()['id']
        client.put(f'/release-qa/projects/{project}/clients/2')
        run = client.post(f'/release-qa/projects/{project}/runs').json()['id']
        for _ in range(200):
            result = client.get(f'/release-qa/projects/{project}/results').json()[0]
            if result['status'] != 'RUNNING':
                break
            time.sleep(.1)
        assert result['approved'] is False
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(f'/release-qa/projects/{project}/results').json() == []
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
        assert client.put(f'/release-qa/projects/{project}/runs/{run}/approve').status_code == 200
        assert client.get(f'/release-qa/projects/{project}/results').json()[0]['approved'] is True
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(f'/release-qa/projects/{project}/results').json()[0]['approved'] is True
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_cannot_publish_report_without_valid_evidence(client, monkeypatch, tmp_path):
    import json
    from types import SimpleNamespace
    from api.auth import get_current_user
    from api.main import app
    from api.qa_projects import database, root

    monkeypatch.setenv('RELEASE_QA_HOME', str(tmp_path))
    monkeypatch.setenv('RELEASE_QA_OPERATOR_IDS', '1')
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1)
    try:
        project = client.post('/release-qa/projects', json={'name': 'Evidence'}).json()['id']
        client.put(f'/release-qa/projects/{project}/clients/2')
        run = 'fixture-run'
        with database() as db:
            db.execute('INSERT INTO runs(id,project) VALUES (?,?)', (run, project))
        stage = root() / project / run
        stage.mkdir(parents=True)
        for report in [
            {'text': 'BLOCKED · synthetic demo', 'checks': []},
            {'text': 'PASS · synthetic demo', 'checks': []},
            {'text': 'PASS · synthetic demo', 'checks': [{'proof': '0-flow.png'}]},
            {'text': 'PASS · synthetic demo', 'checks': [{'proof': '../private.txt'}]},
        ]:
            (stage / 'slack.json').write_text(json.dumps(report))
            assert client.put(f'/release-qa/projects/{project}/runs/{run}/approve').status_code == 409
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=2)
        assert client.get(f'/release-qa/projects/{project}/results').json() == []
    finally:
        app.dependency_overrides.pop(get_current_user, None)
