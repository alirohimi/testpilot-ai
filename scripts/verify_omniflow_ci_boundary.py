"""Preflight a controlled host canary from an otherwise identical container."""
import ipaddress
import socket
import subprocess
import sys


def main():
    addresses = subprocess.check_output(['hostname', '-I'], text=True).split()
    candidates = []
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
            if ip.version == 4 and not ip.is_loopback and not ip.is_link_local and ip.is_private:
                candidates.append(str(ip))
        except ValueError:
            continue
    if not candidates:
        raise RuntimeError('No controlled host address for canary')
    with socket.socket() as server:
        server.bind((candidates[0], 0)); server.listen(1); server.settimeout(2)
        with socket.create_connection(server.getsockname(), timeout=2):
            with server.accept()[0]: pass
        code = '''import socket, sys
from release_qa.omniflow_isolation import independent_boundary_check
if not independent_boundary_check(): sys.exit(2)
s=socket.socket(); s.settimeout(2)
try:
    s.connect((sys.argv[1], int(sys.argv[2])))
except OSError:
    print('host canary blocked; loopback boundary verified')
    sys.exit(0)
sys.exit(3)
'''
        cmd=['docker','run','--rm','--network','none','--cap-drop','ALL','--security-opt','no-new-privileges',
             '--read-only','--tmpfs','/tmp:rw,noexec,nosuid,size=512m','--pids-limit','128',
             '--entrypoint','python','testpilot-omniflow-rehearsal:local','-c',code,candidates[0],str(server.getsockname()[1])]
        result = subprocess.run(cmd, text=True, capture_output=True, timeout=40)
        if result.returncode != 0:
            raise RuntimeError('Container network preflight failed')
        print(result.stdout.strip())


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, subprocess.SubprocessError):
        print('BLOCKED: network preflight failed', file=sys.stderr)
        raise SystemExit(1)
