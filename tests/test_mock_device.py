"""The fake device must behave like IOS XE, or the other tests prove nothing."""

import pytest
from ncclient.operations import RPCError
from ncclient.transport.errors import AuthenticationError, SSHError

from netrewind.changes import BannerMotdChange, LoopbackChange, StaticRouteChange
from netrewind.exceptions import ChangeRejectedError
from netrewind.mock_device import MockDevice
from netrewind.xmlutil import NATIVE_NS, NSMAP, canonical

LOOP = LoopbackChange(100, "10.100.100.1", description="test")


def test_connect_checks_credentials_and_reachability():
    device = MockDevice()
    with pytest.raises(AuthenticationError):
        device.connect(username="cisco", password="wrong")
    device.reachable = False
    with pytest.raises(SSHError):
        device.connect(username="cisco", password="cisco123!")


def test_merge_creates_new_section(client, device):
    client.edit_config(LOOP.config_xml())
    assert device.config_text("n:native/n:interface/n:Loopback[n:name='100']/n:description") \
        == "test"


def test_subtree_filter_returns_only_requested_section(client):
    client.edit_config(LOOP.config_xml())
    data = client.get_config(LOOP.filter_xml())
    assert len(data.xpath("//n:Loopback", namespaces=NSMAP)) == 1
    assert data.xpath("//n:hostname", namespaces=NSMAP) == []


def test_filter_for_missing_section_returns_empty_data(client):
    assert len(client.get_config(LOOP.filter_xml())) == 0


def test_remove_deletes_section_and_empty_parents(client, device):
    before = canonical(device.running)
    route = StaticRouteChange("10.9.0.0", "255.255.255.0", "10.10.20.254")
    client.edit_config(route.config_xml())
    client.edit_config(route.removal_xml())
    assert canonical(device.running) == before


def test_replace_restores_leaf(client, device):
    original = client.get_config().xpath("//n:motd/n:banner", namespaces=NSMAP)[0]
    client.edit_config(BannerMotdChange("changed").config_xml())
    client.edit_config(BannerMotdChange("changed").restore_xml(original))
    assert device.config_text("n:native/n:banner/n:motd/n:banner") == original.text


@pytest.mark.parametrize("change", [
    StaticRouteChange("10.9.0.0", "255.255.255.0", "10.10.20.48"),   # next hop = itself
    LoopbackChange(5, "10.10.20.200", "255.255.255.255"),            # overlaps Gi1
])
def test_device_side_rules_reject_and_leave_config_untouched(client, device, change):
    before = canonical(device.running)
    with pytest.raises(ChangeRejectedError, match="refused"):
        client.edit_config(change.config_xml())
    assert canonical(device.running) == before


def test_route_only_installed_when_next_hop_is_connected(client):
    client.edit_config(StaticRouteChange("10.8.0.0", "255.255.255.0", "10.10.20.254")
                       .config_xml())
    client.edit_config(StaticRouteChange("10.9.0.0", "255.255.255.0", "172.16.99.1")
                       .config_xml())
    flt = '<routing-state xmlns="urn:ietf:params:xml:ns:yang:ietf-routing"/>'
    prefixes = client.get(flt).xpath("//rt:destination-prefix/text()", namespaces=NSMAP)
    assert "10.8.0.0/24" in prefixes and "10.9.0.0/24" not in prefixes


def test_down_interface_fault_injection(client, device):
    client.edit_config(LOOP.config_xml())
    device.down_interfaces.add("Loopback100")
    flt = '<interfaces-state xmlns="urn:ietf:params:xml:ns:yang:ietf-interfaces"/>'
    status = client.get(flt).xpath("//if:interface[if:name='Loopback100']/if:oper-status/text()",
                                   namespaces=NSMAP)
    assert status == ["down"]


def test_lock_denied_when_held_elsewhere(device):
    device.locked_by_other = True
    mgr = device.connect(username="cisco", password="cisco123!")
    with pytest.raises(RPCError):
        mgr.lock(target="running")


def test_create_and_delete_operations(device):
    mgr = device.connect(username="cisco", password="cisco123!")
    create = ('<config xmlns="urn:ietf:params:xml:ns:netconf:base:1.0" '
              'xmlns:nc="urn:ietf:params:xml:ns:netconf:base:1.0"><native xmlns="{}">'
              '<hostname nc:operation="{}">R2</hostname></native></config>')
    with pytest.raises(RPCError):  # hostname already exists
        mgr.edit_config(create.format(NATIVE_NS, "create"))
    mgr.edit_config(create.format(NATIVE_NS, "delete"))
    with pytest.raises(RPCError):  # already deleted
        mgr.edit_config(create.format(NATIVE_NS, "delete"))
