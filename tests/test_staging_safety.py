import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from release_qa.staging_safety import FixtureWorker, RealWorker, Status


@pytest.fixture
def servers():
    requests = [[], []]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests[self.server.index].append(self.path)
            if self.path == '/redirect':
                self.send_response(302)
                self.send_header('Location', f'http://127.0.0.1:{other.server_port}/outside')
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'<img src="http://127.0.0.1:' + str(other.server_port).encode() + b'/outside"> PRIVATE_FIXTURE')
        def log_message(self, *args): pass
    first = ThreadingHTTPServer(('127.0.0.1', 0), Handler); first.index = 0
    other = ThreadingHTTPServer(('127.0.0.1', 0), Handler); other.index = 1
    for s in (first, other): threading.Thread(target=s.serve_forever, daemon=True).start()
    yield first, other, requests
    for s in (first, other): s.shutdown(); s.server_close()


def test_fixture_worker_blocks_foreign_destination_redirect_and_subresource(servers):
    first, other, seen = servers
    origin=f'http://127.0.0.1:{first.server_port}'
    foreign=f'http://127.0.0.1:{other.server_port}'
    worker=FixtureWorker(first.server_port, ['/ok', '/redirect'])
    assert worker.check(origin+'/ok') == {'status': Status.PASS, 'step': 'fixture_check'}
    assert worker.check(foreign+'/outside')['status'] == Status.BLOCKED
    assert worker.check(origin+'/redirect')['status'] == Status.BLOCKED
    assert worker.check(origin+'/not-approved')['status'] == Status.BLOCKED
    assert seen == [['/ok', '/redirect'], []]
    assert 'PRIVATE_FIXTURE' not in str(worker.check(origin+'/ok'))


def test_real_worker_denies_before_secrets_or_network():
    class Provider:
        def resolve(self, reference):
            raise AssertionError('secret provider must not be called')
    assert RealWorker(Provider()).run('project-1', 'dummy-reference') == {'status': Status.BLOCKED, 'step': 'staging_unavailable'}


def test_real_worker_never_opens_socket_or_exposes_dummy_secret(monkeypatch):
    import json
    import secrets
    import socket
    value = secrets.token_urlsafe(32)
    calls = []
    class Provider:
        def resolve(self, project_id, reference):
            calls.append((project_id, reference))
            return value
    def denied(*args, **kwargs):
        raise AssertionError('network attempted')
    monkeypatch.setattr(socket, 'socket', denied)
    report = RealWorker(Provider()).run('fixture-project', 'fixture-ref')
    assert calls == []
    assert value not in json.dumps(report)
    assert set(report) == {'status', 'step'}


def test_fixture_worker_rejects_url_variants_and_never_sends_them(servers):
    first, other, seen = servers
    worker = FixtureWorker(first.server_port, ['/ok'])
    for target in (
        f'http://localhost:{first.server_port}/ok',
        f'http://127.0.0.1:{first.server_port}/ok?next=other',
        f'http://127.0.0.1:{first.server_port}/%6fk',
        f'http://127.0.0.1:{first.server_port}/ok#fragment',
    ):
        assert worker.check(target)['status'] == Status.BLOCKED
    assert seen == [[], []]
