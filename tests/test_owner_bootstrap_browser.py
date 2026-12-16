import os
import sys
import socket
import subprocess
import time

import httpx
import pytest

playwright = pytest.importorskip("playwright.sync_api")


def test_local_owner_setup_is_single_use(tmp_path):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    base = f"http://127.0.0.1:{port}"
    env = dict(
        os.environ,
        RELEASE_QA_HOME=str(tmp_path / "data"),
        DATABASE_URL=f"sqlite:///{tmp_path}/app.db",
        PYTHONPATH=".:src",
    )
    env.pop("TESTING", None)
    env.pop("RELEASE_QA_OPERATOR_IDS", None)
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            try:
                if httpx.get(base + "/docs").status_code == 200:
                    break
            except httpx.ConnectError:
                time.sleep(0.1)
        owner = httpx.post(
            base + "/api/v1/auth/register",
            json={"email": "owner@example.test", "password": "password123"},
        ).json()["access_token"]
        other = httpx.post(
            base + "/api/v1/auth/register",
            json={"email": "other@example.test", "password": "password123"},
        ).json()["access_token"]
        headers = {
            "Authorization": "Bearer " + owner,
            "X-Forwarded-For": "198.51.100.1",
        }
        assert (
            httpx.post(
                base + "/release-qa/projects/bootstrap", headers=headers
            ).status_code
            == 403
        )
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.goto(base + "/testpilot-ai/qa-projects.html")
            page.evaluate('(token)=>localStorage.setItem("tp_token",token)', owner)
            page.reload()
            page.get_by_role("button", name="Set up owner").click()
            page.get_by_text("Local owner setup complete.").wait_for()
            page.locator("#name").fill("New workspace")
            page.get_by_role("button", name="Create project").click()
            page.get_by_role("heading", name="New workspace").wait_for()
            page.get_by_role("button", name="Projects", exact=True).click()
            page.get_by_role(
                "button", name="Create private operator invitation"
            ).click()
            page.wait_for_function(
                "document.querySelector('#operator-invite-link').value.length > 0"
            )
            invitation = page.locator("#operator-invite-link").input_value()
            other_page = browser.new_page(viewport={"width": 390, "height": 844})
            other_page.goto(base + "/testpilot-ai/qa-projects.html")
            other_page.evaluate(
                '(token)=>localStorage.setItem("tp_token",token)', other
            )
            other_page.goto(invitation)
            other_page.reload()
            other_page.get_by_role("button", name="Accept invitation").click()
            other_page.get_by_text("Invitation accepted.").wait_for()
            other_page.locator("#name").fill("Operator project")
            other_page.get_by_role("button", name="Create project").click()
            other_page.get_by_role("heading", name="Operator project").wait_for()
            browser.close()
        assert (
            httpx.post(
                base + "/release-qa/projects/bootstrap",
                headers={"Authorization": "Bearer " + other},
            ).status_code
            == 409
        )

    finally:
        process.terminate()
        process.wait(timeout=10)
