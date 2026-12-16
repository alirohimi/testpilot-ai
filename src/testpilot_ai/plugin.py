"""Opt-in pytest failure triage with sanitized summaries."""
from .scrubber import scrub_text
from .triage import triage_failure


def pytest_addoption(parser):
    group = parser.getgroup("testpilot")
    group.addoption("--testpilot", action="store_true", help="Show sanitized failure triage")
    group.addoption("--testpilot-scrub", action="store_true", help="Scrub TestPilot output")
    group.addoption("--testpilot-classify", action="store_true", help="Classify failures")
    group.addoption("--testpilot-api-key", default=None, help="Reserved for compatibility")


def pytest_configure(config):
    if config.getoption("--testpilot"):
        config.pluginmanager.register(FailureTriage(), "testpilot-triage")


class FailureTriage:
    def __init__(self):
        self.failures = []

    def pytest_runtest_logreport(self, report):
        if report.failed and report.when in ("setup", "call", "teardown"):
            safe_error = scrub_text(str(report.longrepr or ""))
            self.failures.append((scrub_text(report.nodeid), triage_failure(safe_error)))

    def pytest_terminal_summary(self, terminalreporter):
        if not self.failures:
            return
        terminalreporter.section("TestPilot AI triage")
        for nodeid, result in self.failures:
            terminalreporter.write_line(f"{nodeid}: {result['rule']} — {result['suggested_fix']}")
