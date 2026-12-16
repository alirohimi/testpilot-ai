"""Fail-closed staging contract and loopback-only fixture transport.

This module does not implement an OS network boundary or run a real browser.
It is not wired into the project API or the staging UI.
"""
from enum import StrEnum
from http.client import HTTPConnection, HTTPException
from typing import Protocol


class Status(StrEnum):
    PASS = 'PASS'
    BLOCKED = 'BLOCKED'


class SecretProvider(Protocol):
    def resolve(self, project_id: str, reference: str) -> str: ...


class RealWorker:
    """Real execution stays unavailable until the deployment boundary is verified."""

    def __init__(self, provider: SecretProvider):
        self._provider = provider

    def run(self, project_id: str, credential_reference: str) -> dict:
        return {'status': Status.BLOCKED, 'step': 'staging_unavailable'}


class FixtureWorker:
    """Make one direct GET to a preconfigured loopback fixture, with no redirects."""

    def __init__(self, port: int, paths: list[str]):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Invalid fixture port')
        if not paths or any(not isinstance(p, str) or not p.startswith('/') or p.startswith('//') or any(c in p for c in '?#%\\\r\n') for p in paths):
            raise ValueError('Invalid fixture path')
        self._port = port
        self._targets = {f'http://127.0.0.1:{port}{path}': path for path in paths}

    def check(self, target: str) -> dict:
        result = {'status': Status.BLOCKED, 'step': 'fixture_check'}
        path = self._targets.get(target)
        if path is None:
            return result
        conn = HTTPConnection('127.0.0.1', self._port, timeout=2)
        try:
            conn.request('GET', path, headers={'Connection': 'close'})
            response = conn.getresponse()
            if response.status == 200:
                result['status'] = Status.PASS
        except (OSError, HTTPException):
            pass
        finally:
            conn.close()
        return result
