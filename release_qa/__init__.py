"""Offline synthetic staging. Only trusted, bundled HTML enters the browser."""

import fcntl
import json
import multiprocessing
import re
import shutil
from pathlib import Path

from testpilot_ai.classifier import TestPilotClassifier
from testpilot_ai.triage import TriageEngine

DEMO = Path(__file__).with_name("demo.html")
EXPECTED = {
    "login": "Welcome demo",
    "booking": "Reserved 14:00",
    "confirmation": "Confirmed DEMO-42",
}
SCENARIOS = ("normal", "intermittent", "repeat", "missing", "blocked")


def stage_path(root, build):
    if (
        not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}", build)
        or build == "last-pass"
    ):
        raise ValueError("Invalid demo deployment")
    return root / build


def deploy(root, build, scenario="normal"):
    if scenario not in SCENARIOS:
        raise ValueError("Invalid scenario")
    stage = stage_path(root, build)
    stage.mkdir(parents=True, exist_ok=True)
    with (stage / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (stage / "ready").exists():
            shutil.copyfile(DEMO, stage / "index.html")
            (stage / "ready").write_text(scenario)
    return stage


def observe(page, stage, journey, scenario, index, booking_time="14:00", retry=False):
    # Replay prerequisites on a fresh synthetic page. No persistent writes.
    page.goto("https://demo.invalid/")
    page.get_by_label("Demo account").fill("demo")
    page.get_by_text("Sign in").click()
    if journey != "login":
        page.get_by_label("Time").select_option(booking_time)
        if journey == "booking":
            if scenario == "repeat" or (scenario == "intermittent" and not retry):
                page.evaluate("window.fault='Unavailable'")
            elif scenario == "missing":
                page.evaluate("window.fault=''")
        page.get_by_text("Reserve").click()
    if journey == "confirmation":
        page.get_by_text("Confirm reservation").click()
    expected = f"Reserved {booking_time}" if journey == "booking" else EXPECTED[journey]
    raw = page.locator("output").inner_text()
    actual = (
        raw
        if raw in (*EXPECTED.values(), "Reserved 09:00", "Unavailable")
        else "unknown"
    )
    proof = f"{index}-{journey}.png"
    page.screenshot(path=stage / proof)
    row = dict(
        journey=journey,
        expected=expected,
        actual=actual,
        proof=proof,
        passed=actual == expected,
    )
    if not row["passed"]:
        message = f"AssertionError: expected {expected}, observed {actual}"
        row["classification"] = TestPilotClassifier().classify(message).value
        row["triage"] = TriageEngine().triage(message)["category"]
    return row


def assess(
    page, stage, scenario, checks, retry_limit=1, booking_time="14:00", steps=None
):
    for journey in steps or EXPECTED:
        checks.append(
            observe(page, stage, journey, scenario, len(checks), booking_time)
        )
    failed = [r for r in checks if not r["passed"]]
    if not failed:
        return "PASS"
    if len(failed) != 1 or failed[0]["actual"] == "unknown":
        return "NEEDS REVIEW"
    if retry_limit == 0:
        return "NEEDS REVIEW"
    first = failed[0]
    retry = observe(
        page, stage, first["journey"], scenario, len(checks), booking_time, retry=True
    )
    checks.append(retry)
    if retry["passed"]:
        return "INTERMITTENT"
    if first["actual"] == retry["actual"]:
        return "REPRODUCIBLE FAILURE"
    return "NEEDS REVIEW"


def worker(stage, retry_limit=1, booking_time="14:00", steps=None):
    from playwright.sync_api import sync_playwright

    checks = []
    scenario = (stage / "ready").read_text()
    html = (stage / "index.html").read_bytes()
    if scenario not in SCENARIOS or scenario == "blocked" or html != DEMO.read_bytes():
        return
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(service_workers="block", offline=True)
        page.set_default_timeout(3000)

        def intercept(route):
            if (
                route.request.url == "https://demo.invalid/"
                and route.request.method == "GET"
            ):
                route.fulfill(body=html, content_type="text/html")
            else:
                route.abort()

        page.context.route("**/*", intercept)
        status = assess(page, stage, scenario, checks, retry_limit, booking_time, steps)
        browser.close()
    (stage / "result.json").write_text(json.dumps([status, checks]))


def local_slack(stage, path, status, checks, reason):
    lines = [f"{status} · staging · {stage.name}"]
    if reason:
        lines.append(reason)
    for row in checks:
        lines.append(
            "{journey}: expected {expected}, observed {actual} · {proof}".format(**row)
        )
    if status != "PASS":
        baseline = stage.parent / "last-pass"
        if baseline.exists():
            previous = json.loads(baseline.read_text())
            changes = [
                r["journey"]
                for r in checks
                if r["actual"] != previous["values"][r["journey"]]
            ]
            if changes:
                lines.append(
                    f"Changed since {previous['build']}: "
                    + ", ".join(sorted(set(changes)))
                )
        lines.append("Hold for client review.")
    lines.append("Release decision belongs to the client.")
    temp = stage / "payload.tmp"
    temp.write_text(json.dumps({"text": "\n".join(lines), "checks": checks}, indent=2))
    temp.replace(path)


def run(stage, seconds=30, retry_limit=1, booking_time="14:00", steps=None):
    path = stage / "slack.json"
    with (stage / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists():
            return path
        result = stage / "result.json"
        result.unlink(missing_ok=True)
        status, checks, reason = "BLOCKED", [], "Staging or browser unavailable"
        process = multiprocessing.get_context("spawn").Process(
            target=worker, args=(stage, retry_limit, booking_time, steps)
        )
        process.start()
        process.join(max(0, min(seconds, 30)))
        if process.is_alive():
            process.kill()
            process.join()
            reason = "Time budget exhausted"
        elif process.exitcode == 0 and result.exists():
            status, checks = json.loads(result.read_text())
            reason = ""
        if status == "PASS":
            temp = stage / "baseline.tmp"
            temp.write_text(
                json.dumps(
                    dict(
                        build=stage.name,
                        values={r["journey"]: r["actual"] for r in checks},
                    )
                )
            )
            temp.replace(stage.parent / "last-pass")
        local_slack(stage, path, status, checks, reason)
        return path
