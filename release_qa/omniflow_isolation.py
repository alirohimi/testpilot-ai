"""Local demo only: inspect the worker's network namespace outside Chromium."""
import socket
from pathlib import Path


def network_table_safe(interfaces, ipv4_routes, ipv6_interfaces):
    lines = ipv4_routes.splitlines()
    return (set(interfaces) == {'lo'} and bool(lines)
            and lines[0].split()[:2] == ['Iface', 'Destination']
            and not any(line.strip() for line in lines[1:])
            and bool(ipv6_interfaces) and set(ipv6_interfaces) == {'lo'})


def _container_marker_present():
    return Path('/.dockerenv').is_file()


def independent_boundary_check():
    try:
        if not _container_marker_present():
            return False
        status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
        if int(status['CapEff'].strip(), 16) != 0 or status['NoNewPrivs'].strip() != '1':
            return False
        interfaces = [name for _, name in socket.if_nameindex()]
        ipv4 = Path('/proc/net/route').read_text()
        ipv6 = [line.split()[-1] for line in Path('/proc/net/ipv6_route').read_text().splitlines() if line.split()]
        if not network_table_safe(interfaces, ipv4, ipv6):
            return False
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            listener.settimeout(1)
            with socket.create_connection(listener.getsockname(), timeout=1):
                with listener.accept()[0]:
                    pass
        return True
    except (OSError, ValueError, IndexError, KeyError):
        return False
