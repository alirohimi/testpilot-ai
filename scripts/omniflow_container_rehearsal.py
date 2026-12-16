"""Local synthetic rehearsal; refuses to start without a closed network."""
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from release_qa.omniflow_isolation import independent_boundary_check


def start_services(rehearsal):
    if not independent_boundary_check():
        print('BLOCKED: isolated container boundary not verified; demo not connected.', flush=True)
        return 1
    # Check independently of the browser, before starting either service.
    with tempfile.TemporaryDirectory(prefix='qa-demo-', dir='/tmp') as directory:
        env = {'PATH': os.defpath + ':/usr/local/bin', 'HOME': directory, 'TMPDIR': directory,
               'PLAYWRIGHT_BROWSERS_PATH':os.environ.get('PLAYWRIGHT_BROWSERS_PATH', '/ms-playwright'),
               'PYTHONDONTWRITEBYTECODE':'1', 'SECRET_KEY':secrets.token_urlsafe(32),
               'RELEASE_QA_HOME':directory+'/runs', 'RELEASE_QA_OPERATOR_IDS':'1',
               'DATABASE_URL':'sqlite:///'+directory+'/app.db'}
        commands = [
            [sys.executable, '-m', 'http.server', '4173', '--bind', '127.0.0.1', '--directory', '/app/omniflow'],
            [sys.executable, '-m', 'uvicorn', 'api.main:app', '--host', '127.0.0.1', '--port', '8765'],
        ]
        processes = []
        try:
            for command in commands:
                processes.append(subprocess.Popen(command, env=env, cwd='/app', stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            opener = build_opener(ProxyHandler({}))
            for url in ('http://127.0.0.1:4173/', 'http://127.0.0.1:8765/docs'):
                for _ in range(100):
                    if any(process.poll() is not None for process in processes):
                        raise RuntimeError('Local demo service exited')
                    try:
                        with opener.open(url, timeout=1) as response:
                            if response.status == 200:
                                break
                    except (URLError, TimeoutError):
                        time.sleep(.1)
                else:
                    raise RuntimeError('Local demo service unavailable')
            rehearsal(directory)
            return 0
        except Exception:
            print('BLOCKED: local rehearsal incomplete or review declined.', flush=True)
            return 1
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main():
    from release_qa.omniflow_rehearsal import run_rehearsal
    return start_services(lambda directory: run_rehearsal(directory + '/runs'))


if __name__ == '__main__':
    raise SystemExit(main())
