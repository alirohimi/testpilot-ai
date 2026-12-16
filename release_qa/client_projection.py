"""Conservative projection for a future trusted publication boundary.

Not connected to the demo API. Caller must load the reviewed run and immutable
approved plan from authoritative project-scoped storage, not from a client.
"""
import re


class PublicationDenied(ValueError):
    """The input cannot be safely published."""


REASONS = {
    'PASS': {'ASSERTIONS_PASSED'},
    'INTERMITTENT': {'PASSED_ON_RETRY'},
    'REPRODUCIBLE_FAILURE': {'ASSERTION_FAILED_TWICE'},
    'NEEDS_REVIEW': {'ASSERTION_FAILED', 'INSUFFICIENT_EVIDENCE'},
    'BLOCKED': {'EXECUTION_BLOCKED', 'TIME_LIMIT'},
}
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z')
LABEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}\Z')


def project_report(plan: dict, run: dict, *, sensitive_values=()) -> dict:
    """Return an allowlisted client report from server-trusted records only."""
    try:
        if run.get('approved') is not True or run['plan_id'] != plan['id']:
            raise PublicationDenied()
        if not isinstance(plan['id'], str) or not IDENTIFIER.fullmatch(plan['id']):
            raise PublicationDenied()
        build = plan['build_id']
        if not isinstance(build, str) or not IDENTIFIER.fullmatch(build):
            raise PublicationDenied()
        approved = plan['journeys']
        rows = run['journeys']
        if not isinstance(approved, list) or len(approved) != 3 or not isinstance(rows, list) or len(rows) != 3:
            raise PublicationDenied()
        ids = [item['id'] for item in approved]
        if len(set(ids)) != 3 or any(not isinstance(i, str) or not IDENTIFIER.fullmatch(i) for i in ids):
            raise PublicationDenied()
        by_id = {row['id']: row for row in rows}
        if len(by_id) != 3 or set(by_id) != set(ids):
            raise PublicationDenied()
        values = [build]
        output = []
        for journey in approved:
            name = journey['name']
            if not isinstance(name, str) or not LABEL.fullmatch(name):
                raise PublicationDenied()
            values.append(name)
            row = by_id[journey['id']]
            outcome, reason = row['outcome'], row['reason']
            attempts, elapsed = row['attempts'], row['elapsed_ms']
            if outcome not in REASONS or reason not in REASONS[outcome]:
                raise PublicationDenied()
            if type(attempts) is not int or attempts not in (1, 2) or type(elapsed) is not int or not 0 <= elapsed <= 30000:
                raise PublicationDenied()
            if (outcome in ('INTERMITTENT', 'REPRODUCIBLE_FAILURE') and attempts != 2) or (outcome == 'PASS' and attempts != 1):
                raise PublicationDenied()
            output.append({'name': name, 'outcome': outcome, 'reason': reason, 'attempts': attempts, 'elapsed_ms': elapsed})
        sensitive_values = tuple(sensitive_values)
        if any(not isinstance(secret, str) or not secret for secret in sensitive_values):
            raise PublicationDenied()
        if any(secret in value for secret in sensitive_values for value in values):
            raise PublicationDenied()
        return {'build_id': build, 'journeys': output}
    except (KeyError, TypeError, AttributeError):
        raise PublicationDenied() from None
