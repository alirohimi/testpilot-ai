"""Exercise the bundled fixture runner against a benign local network canary."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from release_qa import flows


def test_fixture_browser_does_not_reach_another_loopback_service(tmp_path, monkeypatch):
    seen = []

    class Canary(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Canary)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        target = f'http://127.0.0.1:{server.server_port}'
        html = f'''<h1>Fixture ready</h1><p id="done">Waiting</p>
          <img src="{target}/image" onerror="document.querySelector('#done').textContent='Blocked request observed'">
          <script>fetch('{target}/fetch').catch(()=>{{}})</script>'''
        monkeypatch.setitem(flows.FIXTURES, '/network-canary', html)
        flows.worker(tmp_path, [
            {'action': 'open', 'value': '/network-canary'},
            {'action': 'verify', 'value': 'Blocked request observed'},
        ])
        result = json.loads((tmp_path / 'result.json').read_text())
        assert result['text'].startswith('PASS')
        assert seen == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
