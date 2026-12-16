"""A mobile browser exercises the authenticated console end to end."""

import os
import socket
import subprocess
import time
import sys

import httpx
import pytest

playwright = pytest.importorskip("playwright.sync_api")


@pytest.mark.parametrize("viewport", [{"width": 390, "height": 844}, {"width": 1440, "height": 900}])
def test_operator_workflow(tmp_path, viewport):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    base = f"http://127.0.0.1:{port}"
    env = dict(
        os.environ,
        RELEASE_QA_HOME=str(tmp_path / "data"),
        RELEASE_QA_OPERATOR_IDS="1",
        DATABASE_URL=f"sqlite:///{tmp_path}/app.db",
        PYTHONPATH=".:src",
    )
    env.pop("TESTING", None)
    proc = subprocess.Popen(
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
        response = httpx.post(
            base + "/api/v1/auth/register",
            json={"email": "operator@example.test", "password": "password123"},
        )
        assert response.status_code == 200, response.text
        token = response.json()["access_token"]
        response = httpx.post(
            base + "/api/v1/auth/register",
            json={"email": "client@example.test", "password": "password123"},
        )
        assert response.status_code == 200
        client_token = response.json()["access_token"]
        with playwright.sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/chromium")
            page = browser.new_page(viewport=viewport)
            page.set_default_timeout(6000)
            page.goto(base + "/testpilot-ai/release-qa.html")
            page.evaluate('(token) => localStorage.setItem("tp_token", token)', token)
            page.reload()
            page.locator("#project").fill("Mobile Studio")
            page.locator("#scenario").select_option("repeat")
            page.locator("#retry").select_option("1")
            page.locator("#booking-time").select_option("09:00")
            page.get_by_role("button", name="Save configuration").click()
            page.get_by_text("Configuration saved.").wait_for()
            page.reload()
            assert page.locator("#project").input_value() == "Mobile Studio"
            assert page.locator("#scenario").input_value() == "repeat"
            assert page.locator("#booking-time").input_value() == "09:00"
            page.get_by_role("button", name="Run QA", exact=True).click()
            page.get_by_text("REPRODUCIBLE FAILURE", exact=False).first.wait_for(
                timeout=30000
            )
            page.locator("#runs button").first.click()
            page.get_by_role("heading", name="Simulated Slack report").wait_for()
            page.wait_for_function(
                "document.querySelectorAll('#evidence img').length === 4"
            )
            assert page.locator("#evidence img").count() == 4
            assert page.locator("#evidence img").first.evaluate(
                "(i) => i.complete && i.naturalWidth > 0"
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator("#client-id").fill("2")
            page.get_by_role("button", name="Share this result").click()
            page.get_by_text("Result shared with client.").wait_for()
            client_page = browser.new_page(viewport={"width": 390, "height": 844})
            client_page.goto(base + "/testpilot-ai/client-results.html")
            client_page.evaluate(
                '(token) => localStorage.setItem("tp_token", token)', client_token
            )
            client_page.reload()
            client_page.get_by_role(
                "button", name="Mobile Studio · REPRODUCIBLE FAILURE"
            ).click()
            client_page.wait_for_function(
                "document.querySelectorAll('#detail img').length === 4"
            )
            client_page.get_by_text(
                "Expected: Reserved 09:00", exact=False
            ).first.wait_for()
            assert client_page.locator("#detail img").first.evaluate(
                "i => i.complete && i.naturalWidth > 0"
            )
            assert client_page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )
            assert client_page.get_by_role("button", name="Run QA").count() == 0
            client_page.reload()
            client_page.get_by_role(
                "button", name="Mobile Studio · REPRODUCIBLE FAILURE"
            ).wait_for()
            page.get_by_role("button", name="Revoke access").click()
            page.get_by_text("Client access revoked.").wait_for()
            client_page.reload()
            client_page.get_by_text("No shared results yet.").wait_for()
            page.goto(base + "/testpilot-ai/qa-projects.html")
            page.locator("#name").fill("Project One")
            page.get_by_role("button", name="Create project").click()
            page.get_by_text("Legacy demo checks", exact=True).first.click()
            assert page.locator("#environment").input_value() == "demo"
            assert page.locator("#environment option").nth(1).is_disabled()
            page.locator("#s1").select_option("booking")
            page.locator("#s2").select_option("login")
            page.locator("#time").select_option("09:00")
            page.get_by_role("button", name="Validate and save journey").click()
            page.get_by_text("Journey validated and saved.").wait_for()
            page.locator("#client").fill("2")
            page.get_by_role("button", name="Add client to project").click()
            page.get_by_text("Client added.").wait_for()
            page.get_by_role("button", name="Run test").click()
            page.get_by_role("button", name="Approve for clients").wait_for(
                timeout=30000
            )
            page.get_by_role("button", name="Approve for clients").click()
            page.get_by_text("Result approved.", exact=False).wait_for()
            page.get_by_text("Shared with assigned clients").first.wait_for()
            client_page.goto(base + "/testpilot-ai/qa-projects.html")
            client_page.get_by_role("button", name="Project One · client").click()
            client_page.get_by_text(
                "booking · expected Reserved 09:00", exact=False
            ).wait_for()
            client_page.wait_for_function(
                "document.querySelectorAll('#results img').length === 3"
            )
            assert (
                client_page.get_by_role("button", name="Run test").count()
                == 0
            )
            assert client_page.locator("#owner-setup").is_hidden()
            assert client_page.locator("#create-section").is_hidden()
            assert client_page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth"
            )
            page.goto(base + "/testpilot-ai/qa-projects.html")
            def button(name):
                return page.get_by_role("button", name=name, exact=True)

            def build(name, route, label, value, action, expected):
                page.locator("#name").fill(name)
                button("Create project").click()
                button("Build journey").click()
                for i, kind in enumerate(["open", "fill", "verify", "click"], 1):
                    page.locator("#add-step").click()
                    page.get_by_label(f"Action {i}").select_option(kind)
                    if i == 1:
                        page.get_by_label("Route 1").select_option(route)
                    if i == 2:
                        page.get_by_label("Target 2").fill(label)
                        page.get_by_label("Value 2").fill(value)
                    if i == 3:
                        page.get_by_label("Value 3").fill(expected)
                    if i == 4:
                        page.get_by_label("Target 4").fill(action)
                    button("Done").click()
                assert button("Run test").is_disabled()
                third = page.locator('[data-step-card="2"]')
                fourth = page.locator('[data-step-card="3"]')
                third.drag_to(fourth)
                assert "Click" in third.inner_text()
                third.press("Alt+ArrowDown")
                assert "Verify text" in third.inner_text()
                fourth.click()
                button("Move step 4 up").click()
                button("Done").click()
                for journey in ("1", "2"):
                    page.locator("#journey-select").select_option(journey)
                    page.get_by_role("button", name="Add step").click()
                    button("Done").click()
                    page.get_by_role("button", name="Add step").click()
                    page.get_by_label("Action 2").select_option("verify")
                    page.get_by_label("Value 2").fill("Studio booking")
                    button("Done").click()
                page.locator("#journey-select").select_option("0")
                button("Validate and save suite").click()
                page.get_by_text("Suite validated and saved.").wait_for()
                page.reload()
                button(name + " · operator").click()
                third.wait_for()
                assert action in third.inner_text() and expected in fourth.inner_text()
                assert value in page.locator('[data-step-card="1"]').inner_text()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=tmp_path / f"{name}-{viewport['width']}.png")
                page.locator('[data-step-card="1"]').click()
                assert page.get_by_label("Target 2").input_value() == label
                assert page.locator("#flow-steps input:visible").count() == 2
                if viewport["width"] == 390:
                    assert page.locator("#sheet").is_visible()
                    page.screenshot(path=tmp_path / f"{name}-sheet.png")
                button("Done").click()
                button("Settings").click()

            build("Support Desk", "/support", "Issue", "Demo issue", "Send request", "Request received")
            page.get_by_role("button", name="Create private client invitation").click()
            page.get_by_text("Private invitation created.", exact=False).wait_for()
            invitation = page.locator("#invite-link").input_value()
            client_page.goto(invitation)
            client_page.get_by_role("button", name="Accept invitation").click()
            client_page.get_by_text("Invitation accepted.").wait_for()
            page.get_by_role("button", name="Run test").click()
            page.get_by_role("button", name="Approve for clients").wait_for(
                timeout=30000
            )
            page.get_by_role("button", name="Approve for clients").click()
            page.get_by_text("Result approved.", exact=False).wait_for()
            client_page.goto(base + "/testpilot-ai/qa-projects.html")
            client_page.get_by_role("button", name="Support Desk · client").click()
            client_page.get_by_text(
                "Journey 1 · attempt 1 · expected Text present", exact=False
            ).wait_for()
            client_page.locator("#results img").first.wait_for()
            assert client_page.locator("#flow-steps").is_hidden()
            client_page.locator("#results img").first.scroll_into_view_if_needed()
            client_page.screenshot(path=tmp_path / f"client-report-{viewport['width']}.png")
            page.goto(base + "/testpilot-ai/qa-projects.html")
            build("Studio Flow", "/booking", "Name", "Demo", "Book", "Booking confirmed")
            page.locator("#client").fill("2")
            page.get_by_role("button", name="Add client to project").click()
            page.get_by_role("button", name="Run test").click()
            page.get_by_role("button", name="Approve for clients").wait_for(
                timeout=30000
            )
            page.get_by_role("button", name="Approve for clients").click()
            page.get_by_text("Result approved.", exact=False).wait_for()
            client_page.goto(base + "/testpilot-ai/qa-projects.html")
            client_page.get_by_role("button", name="Studio Flow · client").click()
            client_page.get_by_text(
                "Journey 1 · attempt 1 · expected Text present", exact=False
            ).wait_for()
            client_page.locator("#results img").first.wait_for()
            browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
