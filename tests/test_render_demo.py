import base64
import importlib

from fastapi.testclient import TestClient


def test_gated_demo_restricts_routes(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_GATE_PASSWORD", "g" * 40)
    monkeypatch.setenv("DEMO_LOGIN_PASSWORD", "p" * 40)
    monkeypatch.setenv("SECRET_KEY", "s" * 40)
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path / "data"))
    from demo import app as demo

    importlib.reload(demo)
    with TestClient(demo.app, base_url="https://testserver") as client:
        assert client.get("/health").status_code == 200
        assert client.get("/").status_code == 401
        assert client.get("/testpilot-ai/qa-projects.html").status_code == 401
        basic = base64.b64encode(("operator:" + ("g" * 40)).encode()).decode()
        assert (
            client.get("/", headers={"Authorization": "Basic " + basic}).status_code
            == 200
        )
        assert client.get("/api/v1/auth/register").status_code == 404
        assert client.post("/api/v1/auth/register", json={}).status_code == 404
        assert client.get("/testpilot-ai/dashboard.html").status_code == 404
        assert client.get("/release-qa/projects").status_code in (401, 403)
        login = client.post(
            "/api/v1/auth/login",
            json={"email": "operator@demo.invalid", "password": "p" * 40},
        )
        assert login.status_code == 200
        bearer = {"Authorization": "Bearer " + login.json()["access_token"]}
        assert (
            client.get("/release-qa/projects/access", headers=bearer).json()["operator"]
            is True
        )
        assert (
            client.post("/release-qa/projects/bootstrap", headers=bearer).status_code
            == 404
        )
