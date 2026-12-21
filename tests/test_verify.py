import pytest

from netrewind.changes import LoopbackChange, StaticRouteChange
from netrewind.exceptions import ChangeFileError
from netrewind.verify import (FAIL, PASS, UNKNOWN, InterfaceUpCheck, RouteInstalledCheck,
                              build_checks)


def no_sleep(_):
    pass


def test_interface_up_passes_and_fails(client, device):
    client.edit_config(LoopbackChange(7, "10.7.7.7").config_xml())
    assert InterfaceUpCheck("Loopback7").run(client, sleep=no_sleep).status == PASS
    device.down_interfaces.add("Loopback7")
    result = InterfaceUpCheck("Loopback7").run(client, attempts=2, sleep=no_sleep)
    assert result.status == FAIL and "down" in result.detail


def test_missing_interface_fails(client):
    assert InterfaceUpCheck("Loopback99").run(client, sleep=no_sleep).status == FAIL


def test_route_check(client):
    client.edit_config(StaticRouteChange("10.5.0.0", "255.255.0.0", "10.10.20.254").config_xml())
    assert RouteInstalledCheck("10.5.0.0/16").run(client, sleep=no_sleep).status == PASS
    assert RouteInstalledCheck("10.6.0.0/16").run(client, sleep=no_sleep).status == FAIL


def test_retries_before_failing(client):
    waits = []
    RouteInstalledCheck("10.6.0.0/16").run(client, attempts=3, delay=1.5, sleep=waits.append)
    assert waits == [1.5, 1.5]


def test_unknown_when_device_returns_no_state(device, client):
    device.oper_available = False
    assert RouteInstalledCheck("10.6.0.0/16").run(client, sleep=no_sleep).status == UNKNOWN
    assert InterfaceUpCheck("GigabitEthernet1").run(client, sleep=no_sleep).status == UNKNOWN


def test_checks_work_with_nmda_state_trees(device, client):
    """IOS XE 17.18+ disables the legacy *-state trees; the checks fall back."""
    device.nmda = True
    client.edit_config(LoopbackChange(9, "10.9.9.9").config_xml())
    client.edit_config(StaticRouteChange("10.4.0.0", "255.255.0.0", "Null0").config_xml())
    assert InterfaceUpCheck("Loopback9").run(client, sleep=no_sleep).status == PASS
    assert RouteInstalledCheck("10.4.0.0/16").run(client, sleep=no_sleep).status == PASS
    assert RouteInstalledCheck("10.6.0.0/16").run(client, sleep=no_sleep).status == FAIL


def test_null0_route_is_always_installed(client):
    client.edit_config(StaticRouteChange("10.3.0.0", "255.255.0.0", "Null0").config_xml())
    assert RouteInstalledCheck("10.3.0.0/16").run(client, sleep=no_sleep).status == PASS


def test_build_checks_from_yaml_specs():
    checks = build_checks([{"type": "interface_up", "interface": "Loopback1"},
                           {"type": "route_installed", "prefix": "10.0.0.0/8"}])
    assert [c.name for c in checks] == ["Loopback1 is up", "route 10.0.0.0/8 in RIB"]
    with pytest.raises(ChangeFileError):
        build_checks([{"type": "route_installed"}])
    with pytest.raises(ChangeFileError):
        build_checks([{"type": "route_installed", "prefix": "10.0.0.1/8"}])
