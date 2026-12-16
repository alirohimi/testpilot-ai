"""Bounded browser executor for two offline synthetic targets."""

import json
import multiprocessing
import shutil

FIXTURES = {
    "/booking": """<!doctype html><title>Studio</title><h1>Studio booking</h1>
<form><label>Name <input required></label><button>Book</button></form><p id="result">Ready</p>
<script>document.querySelector('form').onsubmit=e=>{e.preventDefault();
document.querySelector('#result').textContent='Booking confirmed'}</script>""",
    "/support": """<!doctype html><title>Help</title><h1>Support request</h1>
<form><label>Issue <input required></label><button>Send request</button></form>
<p id="result">Ready</p>
<script>document.querySelector('form').onsubmit=e=>{e.preventDefault();
document.querySelector('#result').textContent='Request received'}</script>""",
}


def worker(stage, steps):
    from playwright.sync_api import sync_playwright

    checks = []
    status = "PASS"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
            context = browser.new_context(offline=True, service_workers="block")

            def route(request):
                url = request.request.url
                path = url.removeprefix("https://demo.invalid")
                if (
                    url.startswith("https://demo.invalid/")
                    and path in FIXTURES
                    and request.request.method == "GET"
                ):
                    request.fulfill(body=FIXTURES[path], content_type="text/html")
                else:
                    request.abort()

            context.route("**/*", route)
            page = context.new_page()
            page.set_default_timeout(2500)
            for step in steps:
                action = step["action"]
                if action == "open":
                    page.goto("https://demo.invalid" + step["value"])
                elif action == "fill":
                    page.get_by_label(step["target"], exact=True).fill(step["value"])
                elif action == "click":
                    page.get_by_role("button", name=step["target"], exact=True).click()
                elif action == "verify":
                    passed = (
                        page.get_by_text(step["value"], exact=True).count() == 1
                        and page.get_by_text(step["value"], exact=True).is_visible()
                    )
                    proof = f"{len(checks)}-flow.png"
                    page.screenshot(
                        path=stage / proof, mask=[page.locator("input,textarea")]
                    )
                    checks.append(
                        {
                            "journey": "Flow assertion",
                            "expected": "Text present",
                            "actual": "Text present" if passed else "Text absent",
                            "passed": passed,
                            "proof": proof,
                        }
                    )
                    if not passed:
                        status = "NEEDS REVIEW"
                        break
            browser.close()
    except Exception:
        status = "BLOCKED"
    (stage / "result.json").write_text(
        json.dumps({"text": status + " · synthetic demo", "checks": checks})
    )


def run_flow(stage, steps):
    result = stage / "result.json"
    result.unlink(missing_ok=True)
    process = multiprocessing.get_context("spawn").Process(
        target=worker, args=(stage, steps)
    )
    process.start()
    process.join(30)
    if process.is_alive():
        process.kill()
        process.join()
    payload = (
        json.loads(result.read_text())
        if result.exists() and process.exitcode == 0
        else {"text": "BLOCKED · time limit or browser unavailable", "checks": []}
    )
    temp = stage / "report.tmp"
    temp.write_text(json.dumps(payload))
    temp.replace(stage / "slack.json")
