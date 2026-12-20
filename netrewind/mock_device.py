"""An in-memory fake of a Cisco IOS XE NETCONF server (modelled on the DevNet
Catalyst 8000V sandbox).

Used by the unit/integration tests, by the Jenkins smoke stage and by the
``--mock`` CLI flag, so the full backup -> change -> rollback flow can run
without a router.  It speaks the same Python API as an ncclient ``Manager``
(``get_config``, ``get``, ``edit_config``, ``lock`` ...) and raises genuine
``ncclient`` ``RPCError`` objects, so :class:`~netrewind.netconf_client.NetconfClient`
is exercised exactly as it is against a real device.

Device-side rules it enforces (the same ones a real IOS XE router enforces and
that a YAML file cannot check on its own):

* an interface IP may not overlap another interface's subnet;
* a static route's next hop may not be one of the router's own addresses;
* a static route prefix may not have host bits set;
* Loopback numbers must be 0-2147483647.

Operational state is derived from the config: interfaces are ``up`` unless
shut down, and a static route is only installed in the RIB when its next hop
sits in a connected subnet (or is ``Null0``) - just like the real thing.

Switches let tests imitate other sandbox situations: ``nmda`` (IOS XE 17.18+
style state trees), ``candidate_mode`` (someone enabled the candidate
datastore), ``lock_denials`` (another user holds the lock for a moment) and
``oper_available`` (no operational data at all).
"""

import copy
import ipaddress
from typing import Dict, List, Optional, Set, Tuple

from lxml import etree
from ncclient.operations import RPCError
from ncclient.transport.errors import AuthenticationError, SSHError

from netrewind.xmlutil import (IETF_INTERFACES_NS, IETF_ROUTING_NS, NATIVE_NS, NC_NS,
                               OPERATION_ATTR, parse)

#: Key leaves of the YANG lists this fake understands (by local element name).
LIST_KEYS: Dict[str, Tuple[str, ...]] = {
    "GigabitEthernet": ("name",),
    "Loopback": ("name",),
    "ip-route-interface-forwarding-list": ("prefix", "mask"),
    "fwd-list": ("fwd",),
    "interface": ("name",),
    "route": ("destination-prefix",),
}

DEFAULT_CAPABILITIES = [
    "urn:ietf:params:netconf:base:1.0",
    "urn:ietf:params:netconf:base:1.1",
    "urn:ietf:params:netconf:capability:writable-running:1.0",
    "urn:ietf:params:netconf:capability:rollback-on-error:1.0",
    "urn:ietf:params:netconf:capability:validate:1.0",
    "urn:ietf:params:netconf:capability:xpath:1.0",
    "http://cisco.com/ns/yang/Cisco-IOS-XE-native"
    "?module=Cisco-IOS-XE-native&revision=2018-07-27",
    "urn:ietf:params:xml:ns:yang:ietf-interfaces?module=ietf-interfaces&revision=2014-05-08",
    "urn:ietf:params:xml:ns:yang:ietf-routing?module=ietf-routing&revision=2015-05-25",
]

INITIAL_CONFIG = """
<data xmlns="{nc}">
  <native xmlns="{native}">
    <version>16.9</version>
    <hostname>Cat8000V</hostname>
    <banner><motd>
      <banner>Welcome to the DevNet Sandbox for Cat8000V and IOS XE</banner>
    </motd></banner>
    <interface>
      <GigabitEthernet>
        <name>1</name>
        <description>MANAGEMENT INTERFACE - DON'T TOUCH ME</description>
        <ip><address><primary>
          <address>10.10.20.48</address><mask>255.255.255.0</mask>
        </primary></address></ip>
      </GigabitEthernet>
    </interface>
  </native>
</data>
""".format(nc=NC_NS, native=NATIVE_NS)

REFUSED = "inconsistent value: Device refused one or more commands"


def _local(tag) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _rpc_error(tag: str, message: str) -> RPCError:
    xml = ('<rpc-error xmlns="{}"><error-type>application</error-type>'
           '<error-tag>{}</error-tag><error-severity>error</error-severity>'
           '<error-message xml:lang="en">{}</error-message></rpc-error>'
           ).format(NC_NS, tag, message)
    return RPCError(etree.fromstring(xml))


def _key_values(el) -> Optional[Tuple[str, ...]]:
    keys = LIST_KEYS.get(_local(el.tag))
    if not keys:
        return None
    values = []
    for key in keys:
        child = el.find("{%s}%s" % (etree.QName(el).namespace, key))
        values.append(child.text.strip() if child is not None and child.text else "")
    return tuple(values)


def _find_match(parent, edit_child):
    for candidate in parent:
        if candidate.tag != edit_child.tag:
            continue
        if _key_values(edit_child) is None or _key_values(candidate) == _key_values(edit_child):
            return candidate
    return None


def _clean(el):
    clone = copy.deepcopy(el)
    for node in clone.iter():
        node.attrib.pop(OPERATION_ATTR, None)
    etree.cleanup_namespaces(clone)
    return clone


def _prune_empty(node) -> None:
    """Drop containers left empty by a remove (a real device does not show them)."""
    while (node is not None and len(node) == 0 and not (node.text or "").strip()
           and _local(node.tag) not in ("native", "data", "config")):
        parent = node.getparent()
        if parent is None:
            return
        parent.remove(node)
        node = parent


def merge(target, edit, inherited: str = "merge") -> None:
    """Apply one ``<edit-config>`` subtree to ``target`` (RFC 6241 sec 7.2, simplified)."""
    for child in edit:
        if not isinstance(child.tag, str):
            continue  # comments
        op = child.get(OPERATION_ATTR, inherited)
        match = _find_match(target, child)
        if op in ("remove", "delete"):
            if match is not None:
                target.remove(match)
                _prune_empty(target)
            elif op == "delete":
                raise _rpc_error("data-missing", "{} does not exist".format(_local(child.tag)))
        elif op == "create" and match is not None:
            raise _rpc_error("data-exists", "{} already exists".format(_local(child.tag)))
        elif op == "replace":
            if match is not None:
                target.replace(match, _clean(child))
            else:
                target.append(_clean(child))
        elif match is None and len(child) == 0:
            target.append(_clean(child))
        elif match is None:
            # Create the container, then recurse so nested operations still apply.
            created = etree.SubElement(target, child.tag)
            merge(created, child, op)
            if len(created) == 0:
                target.remove(created)
        elif len(child) == 0:
            match.text = child.text
        else:
            merge(match, child, op)


def subtree_filter(filter_el, data_el):
    """Return a copy of ``data_el`` reduced by an RFC 6241 subtree filter, or None."""
    result = etree.Element(data_el.tag, nsmap=data_el.nsmap)
    content_matches = [f for f in filter_el if len(f) == 0 and (f.text or "").strip()]
    selections = [f for f in filter_el if f not in content_matches]
    for cm in content_matches:
        leaf = data_el.find(cm.tag)
        if leaf is None or (leaf.text or "").strip() != cm.text.strip():
            return None
    if not selections:
        return copy.deepcopy(data_el)
    for cm in content_matches:
        result.append(copy.deepcopy(data_el.find(cm.tag)))
    found = False
    for sel in selections:
        for child in data_el.findall(sel.tag):
            if len(sel) == 0:
                result.append(copy.deepcopy(child))
                found = True
            else:
                sub = subtree_filter(sel, child)
                if sub is not None:
                    result.append(sub)
                    found = True
    return result if found else None


class _Reply:
    def __init__(self, data_ele):
        self.data_ele = data_ele
        self.data_xml = etree.tostring(data_ele, encoding="unicode")
        self.ok = True


class MockDevice:
    """State of one fake router.  ``device.connect`` is an ncclient-style factory."""

    def __init__(self, username: str = "cisco", password: str = "cisco123!",
                 capabilities: Optional[List[str]] = None):
        self.username = username
        self.password = password
        self.capabilities = list(capabilities or DEFAULT_CAPABILITIES)
        self.running = parse(INITIAL_CONFIG)
        self.reachable = True
        self.locked_by_other = False
        self.locked_by_us = False
        #: Fault injection: reject any edit whose XML contains this text.
        self.fail_edits_containing: Optional[str] = None
        #: Fault injection: report these interfaces as oper-status "down".
        self.down_interfaces: Set[str] = set()
        self.edit_log: List[str] = []
        #: Answer <get> with NMDA trees (interfaces / routing) like IOS XE 17.18+.
        self.nmda = False
        #: False = the device returns no operational data at all.
        self.oper_available = True
        #: Refuse this many lock attempts before granting the lock.
        self.lock_denials = 0
        self.candidate: Optional[etree._Element] = None
        self._candidate_mode = False

    @property
    def candidate_mode(self) -> bool:
        return self._candidate_mode

    @candidate_mode.setter
    def candidate_mode(self, on: bool) -> None:
        """Imitate ``netconf-yang feature candidate-datastore``: running becomes
        read-only and edits must go to candidate followed by <commit>."""
        self._candidate_mode = on
        writable = "urn:ietf:params:netconf:capability:writable-running:1.0"
        cand = "urn:ietf:params:netconf:capability:candidate:1.0"
        self.capabilities = [c for c in self.capabilities if c not in (writable, cand)]
        self.capabilities.append(cand if on else writable)

    # -- ncclient.manager.connect() replacement -------------------------------
    def connect(self, **kwargs) -> "MockManager":
        if not self.reachable:
            raise SSHError("Could not open socket to {}:{}".format(kwargs.get("host"),
                                                                   kwargs.get("port")))
        if kwargs.get("username") != self.username or kwargs.get("password") != self.password:
            raise AuthenticationError("Authentication failed.")
        return MockManager(self)

    # -- helpers used by the manager -------------------------------------------
    @property
    def native(self):
        return self.running.find("{%s}native" % NATIVE_NS)

    def config_text(self, xpath: str) -> Optional[str]:
        found = self.running.xpath(xpath, namespaces={"n": NATIVE_NS})
        return found[0].text if found else None

    def _interfaces(self) -> List[Tuple[str, Optional[ipaddress.IPv4Interface], bool]]:
        result = []
        container = self.native.find("{%s}interface" % NATIVE_NS)
        for intf in (container if container is not None else []):
            name = _local(intf.tag) + (intf.findtext("{%s}name" % NATIVE_NS) or "")
            addr = intf.findtext(".//{%s}primary/{%s}address" % (NATIVE_NS, NATIVE_NS))
            mask = intf.findtext(".//{%s}primary/{%s}mask" % (NATIVE_NS, NATIVE_NS))
            iface = ipaddress.IPv4Interface("{}/{}".format(addr, mask)) if addr and mask else None
            shut = intf.find("{%s}shutdown" % NATIVE_NS) is not None
            result.append((name, iface, shut))
        return result

    def _static_routes(self, native) -> List[Tuple[str, str, List[str]]]:
        routes = []
        for entry in native.iter("{%s}ip-route-interface-forwarding-list" % NATIVE_NS):
            hops = [f.text for f in entry.iter("{%s}fwd" % NATIVE_NS)]
            routes.append((entry.findtext("{%s}prefix" % NATIVE_NS),
                           entry.findtext("{%s}mask" % NATIVE_NS), hops))
        return routes

    def validate(self, candidate) -> None:
        """Enforce the IOS XE rules a YAML file cannot know about."""
        saved, self.running = self.running, candidate
        try:
            interfaces = self._interfaces()
            own_ips = {str(i.ip) for _, i, _ in interfaces if i}
            for name, iface, _ in interfaces:
                if name.startswith("Loopback") and not 0 <= int(name[8:] or -1) <= 2147483647:
                    raise _rpc_error("invalid-value", "{} is out of range".format(name))
                for other, oiface, _ in interfaces:
                    overlap = iface and oiface and iface.network.overlaps(oiface.network)
                    if other != name and overlap:
                        raise _rpc_error("invalid-value", REFUSED)
            for prefix, mask, hops in self._static_routes(candidate.find("{%s}native" % NATIVE_NS)):
                try:
                    ipaddress.IPv4Network("{}/{}".format(prefix, mask), strict=True)
                except ValueError:
                    raise _rpc_error("invalid-value", REFUSED)
                if any(hop in own_ips for hop in hops):
                    raise _rpc_error("invalid-value", REFUSED)
        finally:
            self.running = saved

    def operational(self):
        """Build ietf-interfaces / ietf-routing state from the current config."""
        data = etree.Element("{%s}data" % NC_NS, nsmap={None: NC_NS})
        state = etree.SubElement(data, "{%s}interfaces-state" % IETF_INTERFACES_NS,
                                 nsmap={None: IETF_INTERFACES_NS})
        connected = []
        for name, iface, shut in self._interfaces():
            up = not shut and name not in self.down_interfaces
            entry = etree.SubElement(state, "{%s}interface" % IETF_INTERFACES_NS)
            etree.SubElement(entry, "{%s}name" % IETF_INTERFACES_NS).text = name
            etree.SubElement(entry, "{%s}admin-status" % IETF_INTERFACES_NS).text = \
                "down" if shut else "up"
            etree.SubElement(entry, "{%s}oper-status" % IETF_INTERFACES_NS).text = \
                "up" if up else "down"
            if iface and up:
                connected.append((name, iface))

        rs = etree.SubElement(data, "{%s}routing-state" % IETF_ROUTING_NS,
                              nsmap={None: IETF_ROUTING_NS})
        ri = etree.SubElement(rs, "{%s}routing-instance" % IETF_ROUTING_NS)
        etree.SubElement(ri, "{%s}name" % IETF_ROUTING_NS).text = "default"
        rib = etree.SubElement(etree.SubElement(ri, "{%s}ribs" % IETF_ROUTING_NS),
                               "{%s}rib" % IETF_ROUTING_NS)
        etree.SubElement(rib, "{%s}name" % IETF_ROUTING_NS).text = "ipv4-default"
        routes = etree.SubElement(rib, "{%s}routes" % IETF_ROUTING_NS)

        def add_route(prefix, protocol):
            r = etree.SubElement(routes, "{%s}route" % IETF_ROUTING_NS)
            etree.SubElement(r, "{%s}destination-prefix" % IETF_ROUTING_NS).text = prefix
            etree.SubElement(r, "{%s}source-protocol" % IETF_ROUTING_NS).text = protocol

        for _, iface in connected:
            add_route(str(iface.network), "direct")

        def reachable_hop(hop):
            if hop == "Null0":
                return True
            try:
                address = ipaddress.IPv4Address(hop)
            except ValueError:
                return any(name == hop for name, _ in connected)
            return any(address in iface.network for _, iface in connected)

        for prefix, mask, hops in self._static_routes(self.native):
            reachable = any(reachable_hop(h) for h in hops)
            if reachable:
                add_route(str(ipaddress.IPv4Network("{}/{}".format(prefix, mask))), "static")
        if not self.oper_available:
            return etree.Element("{%s}data" % NC_NS, nsmap={None: NC_NS})
        if self.nmda:
            return self._as_nmda(data)
        return data

    @staticmethod
    def _as_nmda(data):
        """Rename the legacy *-state trees to their NMDA equivalents."""
        state = data.find("{%s}interfaces-state" % IETF_INTERFACES_NS)
        state.tag = "{%s}interfaces" % IETF_INTERFACES_NS
        rs = data.find("{%s}routing-state" % IETF_ROUTING_NS)
        rs.tag = "{%s}routing" % IETF_ROUTING_NS
        instance = rs.find("{%s}routing-instance" % IETF_ROUTING_NS)
        rs.append(instance.find("{%s}ribs" % IETF_ROUTING_NS))
        rs.remove(instance)
        return data


class MockManager:
    """Implements the subset of ``ncclient.manager.Manager`` the tool uses."""

    def __init__(self, device: MockDevice):
        self.device = device
        self.session_id = "4242"
        self.connected = True

    @property
    def server_capabilities(self):
        return list(self.device.capabilities)

    def _filtered(self, source, filter_spec):
        data = etree.Element("{%s}data" % NC_NS, nsmap={None: NC_NS})
        if filter_spec is None:
            for child in source:
                data.append(copy.deepcopy(child))
            return data
        flt = parse(filter_spec[1]) if isinstance(filter_spec[1], str) else filter_spec[1]
        for child in source:
            if child.tag == flt.tag:
                sub = subtree_filter(flt, child)
                if sub is not None:
                    data.append(sub)
        return data

    def get_config(self, source="running", filter=None):  # noqa: A002 - ncclient's name
        return _Reply(self._filtered(self.device.running, filter))

    def get(self, filter=None):  # noqa: A002
        return _Reply(self._filtered(self.device.operational(), filter))

    def edit_config(self, config, target="running", default_operation="merge",
                    error_option=None, **_):
        dev = self.device
        if dev.locked_by_other:
            raise _rpc_error("in-use", "the running datastore is locked by another session")
        if target == "running" and dev.candidate_mode:
            raise _rpc_error("operation-not-supported", "Unsupported capability :writable-running")
        if target == "candidate" and not dev.candidate_mode:
            raise _rpc_error("operation-not-supported", "Unsupported capability :candidate")
        if dev.fail_edits_containing and dev.fail_edits_containing in config:
            raise _rpc_error("operation-failed", REFUSED)
        base = dev.running if target == "running" else (
            dev.candidate if dev.candidate is not None else dev.running)
        staged = copy.deepcopy(base)
        merge(staged, parse(config), default_operation or "merge")
        dev.validate(staged)                     # raises -> datastore untouched (atomic)
        if target == "running":
            dev.running = staged
        else:
            dev.candidate = staged
        dev.edit_log.append(config)
        return _Reply(etree.Element("ok"))

    def commit(self):
        if self.device.candidate is not None:
            self.device.running = self.device.candidate
            self.device.candidate = None
        return _Reply(etree.Element("ok"))

    def discard_changes(self):
        self.device.candidate = None
        return _Reply(etree.Element("ok"))

    def lock(self, target="running"):
        if self.device.lock_denials > 0:
            self.device.lock_denials -= 1
            raise _rpc_error("lock-denied", "Lock failed, lock is already held")
        if self.device.locked_by_other:
            raise _rpc_error("lock-denied", "Lock failed, lock is already held")
        self.device.locked_by_us = True

    def unlock(self, target="running"):
        self.device.locked_by_us = False

    def close_session(self):
        self.connected = False
