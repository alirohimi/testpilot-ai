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
        assert "Unlock demo" in client.get("/").text
        assert "Unlock demo" in client.get("/testpilot-ai/qa-projects.html").text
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


def test_form_gate_rejects_and_unlocks_without_browser_challenge(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_GATE_PASSWORD", "g" * 40)
    monkeypatch.setenv("DEMO_LOGIN_PASSWORD", "p" * 40)
    monkeypatch.setenv("SECRET_KEY", "s" * 40)
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path / "data"))
    from demo import app as demo

    importlib.reload(demo)
    with TestClient(
        demo.app, base_url="https://testserver", follow_redirects=False
    ) as client:
        page = client.get("/")
        assert page.status_code == 303 and page.headers["location"] == "/unlock"
        assert "www-authenticate" not in page.headers
        assert client.get("/release-qa/projects").status_code == 401
        assert "www-authenticate" not in client.get("/release-qa/projects").headers
        assert client.get("/unlock").headers["cache-control"] == "no-store"
        wrong = client.post(
            "/unlock", data={"password": "wrong", "next": "https://evil.test"}
        )
        assert wrong.status_code == 401 and "Invalid" in wrong.text
        assert (
            "www-authenticate" not in wrong.headers and "demo_gate" not in wrong.cookies
        )
        assert client.get("/release-qa/projects").status_code == 401
        success = client.post(
            "/unlock", data={"password": "g" * 40, "next": "https://evil.test"}
        )
        assert success.status_code == 303 and success.headers["location"] == "/"
        cookie = success.headers["set-cookie"].lower()
        assert (
            "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie
        )
        assert client.get("/").status_code == 200
        cached_basic = base64.b64encode(b"operator:bad").decode()
        for _ in range(12):
            assert (
                client.get(
                    "/", headers={"Authorization": "Basic " + cached_basic}
                ).status_code
                == 200
            )
        assert client.get("/release-qa/projects").status_code in (401, 403)


def test_form_gate_rate_limits(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_GATE_PASSWORD", "g" * 40)
    monkeypatch.setenv("DEMO_LOGIN_PASSWORD", "p" * 40)
    monkeypatch.setenv("SECRET_KEY", "s" * 40)
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path / "data"))
    from demo import app as demo

    importlib.reload(demo)
    with TestClient(demo.app, base_url="https://testserver") as client:
        for _ in range(10):
            assert client.post("/unlock", data={"password": "bad"}).status_code == 401
        result = client.post("/unlock", data={"password": "g" * 40})
        assert result.status_code == 429
        assert "www-authenticate" not in result.headers


def test_legacy_basic_attempts_share_gate_rate_limit(monkeypatch, tmp_path):
    monkeypatch.setenv("DEMO_GATE_PASSWORD", "g" * 40)
    monkeypatch.setenv("DEMO_LOGIN_PASSWORD", "p" * 40)
    monkeypatch.setenv("SECRET_KEY", "s" * 40)
    monkeypatch.setenv("RELEASE_QA_HOME", str(tmp_path / "data"))
    from demo import app as demo

    importlib.reload(demo)
    wrong = base64.b64encode(b"operator:bad").decode()
    correct = base64.b64encode(("operator:" + "g" * 40).encode()).decode()
    with TestClient(
        demo.app, base_url="https://testserver", follow_redirects=False
    ) as client:
        for _ in range(10):
            assert (
                client.get("/", headers={"Authorization": "Basic " + wrong}).status_code
                == 303
            )
        response = client.get("/", headers={"Authorization": "Basic " + correct})
        assert response.status_code == 429
        assert "www-authenticate" not in response.headers
