import pytest

from netrewind.changes import (BannerMotdChange, LoopbackChange, StaticRouteChange,
                               load_change_file, parse_change_set)
from netrewind.exceptions import ChangeFileError
from netrewind.xmlutil import NSMAP, OPERATION_ATTR, parse


def doc(*changes, **extra):
    d = {"change_request": {"id": "CR-1", "title": "t"}, "changes": list(changes)}
    d.update(extra)
    return d


LOOP = {"type": "loopback", "number": 100, "ip": "10.1.1.1", "description": "d"}
BANNER = {"type": "banner_motd", "text": "hi"}
ROUTE = {"type": "static_route", "prefix": "10.2.0.0", "mask": "255.255.255.0",
         "next_hop": "10.10.20.254"}


# --- parsing / validation ---------------------------------------------------------
def test_parses_all_three_change_types():
    cs = parse_change_set(doc(LOOP, BANNER, ROUTE, verify=[{"type": "interface_up",
                                                            "interface": "Loopback100"}]))
    assert [c.kind for c in cs.changes] == ["loopback", "banner_motd", "static_route"]
    assert cs.id == "CR-1" and len(cs.checks) == 1
    assert cs.changes[0].mask == "255.255.255.255"  # default /32


def test_more_than_three_changes_rejected():
    with pytest.raises(ChangeFileError, match="at most 3"):
        parse_change_set(doc(LOOP, BANNER, ROUTE, BANNER))


@pytest.mark.parametrize("bad, message", [
    (dict(LOOP, ip="10.1.1.300"), "not a valid IPv4"),
    (dict(LOOP, number=-1), "whole number"),
    (dict(LOOP, number="abc"), "whole number"),
    (dict(LOOP, mask="255.0.255.0"), "contiguous"),
    (dict(ROUTE, prefix="10.2.0.1"), "host bits"),
    (dict(ROUTE, next_hop=None), "missing required field 'next_hop'"),
    (dict(ROUTE, next_hop="Tunnel0"), "IPv4 address or an interface"),
    ({"type": "vlan"}, "unknown change type"),
    (dict(BANNER, text="x" * 201), "200 characters"),
])
def test_invalid_changes_rejected_before_touching_device(bad, message):
    with pytest.raises(ChangeFileError, match=message):
        parse_change_set(doc(bad))


def test_unknown_check_type_rejected():
    with pytest.raises(ChangeFileError, match="verify"):
        parse_change_set(doc(LOOP, verify=[{"type": "ping"}]))


def test_empty_changes_rejected():
    with pytest.raises(ChangeFileError, match="non-empty"):
        parse_change_set({"changes": []})


def test_load_change_file_errors(tmp_path):
    with pytest.raises(ChangeFileError, match="not found"):
        load_change_file(tmp_path / "nope.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("changes: [unclosed")
    with pytest.raises(ChangeFileError, match="not valid YAML"):
        load_change_file(bad)


def test_repo_demo_files_are_valid():
    for name in ("demo_success", "demo_fail_device_reject", "demo_fail_verification"):
        cs = load_change_file("changes/{}.yaml".format(name))
        assert len(cs.changes) == 3


# --- XML payloads -----------------------------------------------------------------
def test_loopback_payload():
    root = parse(LoopbackChange(100, "10.1.1.1", description="d").config_xml())
    loop = root.xpath("n:native/n:interface/n:Loopback", namespaces=NSMAP)[0]
    assert loop.findtext("{*}name") == "100"
    assert loop.xpath("n:ip/n:address/n:primary/n:address/text()", namespaces=NSMAP) == \
        ["10.1.1.1"]


def test_route_payload_and_filter():
    change = StaticRouteChange("10.2.0.0", "255.255.255.0", "10.10.20.254")
    root = parse(change.config_xml())
    assert root.xpath("//n:fwd/text()", namespaces=NSMAP) == ["10.10.20.254"]
    flt = parse(change.filter_xml())
    assert flt.xpath("//n:fwd", namespaces=NSMAP) == []  # filter carries keys only
    assert change.cidr == "10.2.0.0/24"


def test_null0_next_hop_is_accepted():
    cs = parse_change_set(doc(dict(ROUTE, next_hop="Null0")))
    route = cs.changes[0]
    assert route.next_hop == "Null0" and "via Null0" in route.summary()
    assert parse(route.config_xml()).xpath("//n:fwd/text()", namespaces=NSMAP) == ["Null0"]


def test_removal_payload_marks_section_for_remove():
    root = parse(LoopbackChange(100, "10.1.1.1").removal_xml())
    loop = root.xpath("n:native/n:interface/n:Loopback", namespaces=NSMAP)[0]
    assert loop.get(OPERATION_ATTR) == "remove"


def test_restore_payload_replaces_with_backup_copy():
    original = parse('<banner xmlns="http://cisco.com/ns/yang/Cisco-IOS-XE-native">old</banner>')
    root = parse(BannerMotdChange("new").restore_xml(original))
    leaf = root.xpath("n:native/n:banner/n:motd/n:banner", namespaces=NSMAP)[0]
    assert leaf.text == "old" and leaf.get(OPERATION_ATTR) == "replace"
    assert original.get(OPERATION_ATTR) is None  # backup copy left untouched


def test_readback_detects_missing_and_wrong_values():
    change = LoopbackChange(100, "10.1.1.1")
    empty = parse('<data xmlns="urn:ietf:params:xml:ns:netconf:base:1.0"/>')
    assert "not found" in change.readback_problems(empty)[0]
    wrong = parse(change.config_xml().replace("10.1.1.1", "10.9.9.9")
                  .replace("<config", "<data").replace("</config>", "</data>"))
    assert "expected '10.1.1.1'" in change.readback_problems(wrong)[0]
