import importlib
import pytest


def isolation():
    try:
        return importlib.import_module('release_qa.omniflow_isolation')
    except ModuleNotFoundError:
        pytest.fail('Independent isolation checker is missing')


def test_rejects_nonloopback_interface_and_routes():
    m = isolation()
    assert m.network_table_safe(['lo'], 'Iface Destination Gateway Flags\n', ['lo'])
    assert not m.network_table_safe(['lo', 'eth0'], 'Iface Destination Gateway Flags\n', ['lo'])
    assert not m.network_table_safe(['lo'], 'Iface Destination Gateway Flags\neth0 00000000 00000000 0003\n', ['lo'])
    assert not m.network_table_safe(['lo'], 'Iface Destination Gateway Flags\n', ['eth0'])


def test_runtime_checker_fails_closed_when_evidence_unavailable(monkeypatch):
    m = isolation()
    monkeypatch.setattr(m, '_container_marker_present', lambda: False)
    assert m.independent_boundary_check() is False


def test_demo_gate_uses_independent_checker(monkeypatch):
    from release_qa import omniflow_demo
    m = isolation()
    monkeypatch.setattr(m, 'independent_boundary_check', lambda: True)
    assert omniflow_demo.boundary_verified() is True
    monkeypatch.setattr(m, 'independent_boundary_check', lambda: False)
    assert omniflow_demo.boundary_verified() is False
