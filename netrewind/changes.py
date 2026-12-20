"""Change models: YAML change file -> validated objects -> NETCONF XML.

Supported change types (Cisco-IOS-XE-native YANG model):

* ``loopback``      - create/update a Loopback interface with an IPv4 address
* ``banner_motd``   - set the message-of-the-day banner
* ``static_route``  - add an IPv4 static route

Each change knows four things the rollback engine needs:

* ``config_xml()``   - the ``<edit-config>`` payload that makes the change
* ``filter_xml()``   - a subtree filter that reads back only its section
* ``target_xpath``   - where its section lives inside a ``<data>`` reply
* ``removal_xml()``  - a payload that deletes the section (used on rollback
  when the section did not exist before the change)
* ``restore_xml()``  - a payload that puts the backed-up section back (used on
  rollback when the section existed before the change)
"""

import copy
import ipaddress
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from lxml import etree

from netrewind.exceptions import ChangeFileError
from netrewind.xmlutil import NATIVE_NS, NSMAP, OPERATION_ATTR, to_string, wrap_config

#: The project brief limits a change request to three configuration changes.
MAX_CHANGES = 3
SUPPORTED_CHECKS = ("interface_up", "route_installed")


def _el(parent, tag, text=None):
    """Create a child element in the Cisco native namespace."""
    child = etree.SubElement(parent, "{%s}%s" % (NATIVE_NS, tag))
    if text is not None:
        child.text = str(text)
    return child


def _native():
    return etree.Element("{%s}native" % NATIVE_NS, nsmap={None: NATIVE_NS})


def _ipv4(value: Any, field_name: str) -> str:
    try:
        return str(ipaddress.IPv4Address(str(value).strip()))
    except ValueError:
        raise ChangeFileError("{} {!r} is not a valid IPv4 address".format(field_name, value))


#: Interface next hops accepted for static routes (``Null0`` discards traffic and is
#: always installed, which makes it handy for a demo that must work on any router).
_INTERFACE_HOP = re.compile(r"^(Null0|Loopback\d+|GigabitEthernet\d+(/\d+)*)$")


def _next_hop(value: Any, field_name: str) -> str:
    text = str(value).strip()
    if _INTERFACE_HOP.match(text):
        return text
    try:
        return str(ipaddress.IPv4Address(text))
    except ValueError:
        raise ChangeFileError("{} {!r} must be an IPv4 address or an interface such as Null0"
                              .format(field_name, value))


def _mask(value: Any, field_name: str = "mask") -> str:
    mask = _ipv4(value, field_name)
    try:
        ipaddress.IPv4Network("0.0.0.0/{}".format(mask))
    except ValueError:
        raise ChangeFileError("{} {!r} is not a contiguous subnet mask".format(field_name, value))
    return mask


class Change:
    """Base class; subclasses build the XML for one configuration change."""

    kind = "change"

    # --- to be implemented by subclasses ---
    def build(self, native: etree._Element, keys_only: bool = False) -> etree._Element:
        """Add this change's section under ``native`` and return the section element."""
        raise NotImplementedError

    @property
    def target_xpath(self) -> str:
        raise NotImplementedError

    def expected(self) -> Dict[str, str]:
        """XPath (relative to the section element) -> value that must be read back."""
        raise NotImplementedError

    def summary(self) -> str:
        raise NotImplementedError

    # --- shared behaviour ---
    def config_xml(self) -> str:
        native = _native()
        self.build(native)
        return wrap_config(native)

    def filter_xml(self) -> str:
        native = _native()
        self.build(native, keys_only=True)
        return to_string(native, pretty=False)

    def removal_xml(self) -> str:
        native = _native()
        section = self.build(native, keys_only=True)
        section.set(OPERATION_ATTR, "remove")
        return wrap_config(native)

    def restore_xml(self, original: etree._Element) -> str:
        """Payload that puts back ``original`` (the section copied from the backup)."""
        native = _native()
        skeleton = self.build(native, keys_only=True)
        restored = copy.deepcopy(original)
        restored.set(OPERATION_ATTR, "replace")
        skeleton.getparent().replace(skeleton, restored)
        return wrap_config(native)

    def find_section(self, data: etree._Element) -> Optional[etree._Element]:
        found = data.xpath(self.target_xpath, namespaces=NSMAP)
        return found[0] if found else None

    def readback_problems(self, data: etree._Element) -> List[str]:
        """Compare a ``<get-config>`` reply with what this change should have set."""
        section = self.find_section(data)
        if section is None:
            return ["{} not found in running-config after the change".format(self.summary())]
        problems = []
        for xpath, want in self.expected().items():
            nodes = section.xpath(xpath, namespaces=NSMAP)
            got = nodes[0].text.strip() if nodes and nodes[0].text else None
            if got != want:
                problems.append("{}: expected {!r}, device has {!r}".format(xpath, want, got))
        return problems


@dataclass
class LoopbackChange(Change):
    number: int
    ip: str
    mask: str = "255.255.255.255"
    description: str = ""
    kind = "loopback"

    def build(self, native, keys_only=False):
        loop = _el(_el(native, "interface"), "Loopback")
        _el(loop, "name", self.number)
        if not keys_only:
            if self.description:
                _el(loop, "description", self.description)
            primary = _el(_el(_el(loop, "ip"), "address"), "primary")
            _el(primary, "address", self.ip)
            _el(primary, "mask", self.mask)
        return loop

    @property
    def target_xpath(self):
        return "n:native/n:interface/n:Loopback[n:name='{}']".format(self.number)

    def expected(self):
        values = {"n:ip/n:address/n:primary/n:address": self.ip,
                  "n:ip/n:address/n:primary/n:mask": self.mask}
        if self.description:
            values["n:description"] = self.description
        return values

    def summary(self):
        return "Loopback{} {}/{}".format(self.number, self.ip, self.mask)


@dataclass
class BannerMotdChange(Change):
    text: str
    kind = "banner_motd"

    def build(self, native, keys_only=False):
        motd = _el(_el(native, "banner"), "motd")
        if keys_only:
            return motd
        return _el(motd, "banner", self.text)

    @property
    def target_xpath(self):
        return "n:native/n:banner/n:motd/n:banner"

    def removal_xml(self):
        native = _native()
        leaf = _el(_el(_el(native, "banner"), "motd"), "banner")
        leaf.set(OPERATION_ATTR, "remove")
        return wrap_config(native)

    def restore_xml(self, original):
        native = _native()
        motd = self.build(native, keys_only=True)
        restored = copy.deepcopy(original)
        restored.set(OPERATION_ATTR, "replace")
        motd.append(restored)
        return wrap_config(native)

    def expected(self):
        return {".": self.text}

    def summary(self):
        short = self.text if len(self.text) <= 40 else self.text[:37] + "..."
        return 'MOTD banner "{}"'.format(short)


@dataclass
class StaticRouteChange(Change):
    prefix: str
    mask: str
    next_hop: str
    kind = "static_route"

    def build(self, native, keys_only=False):
        entry = _el(_el(_el(native, "ip"), "route"), "ip-route-interface-forwarding-list")
        _el(entry, "prefix", self.prefix)
        _el(entry, "mask", self.mask)
        if not keys_only:
            _el(_el(entry, "fwd-list"), "fwd", self.next_hop)
        return entry

    @property
    def target_xpath(self):
        return ("n:native/n:ip/n:route/n:ip-route-interface-forwarding-list"
                "[n:prefix='{}'][n:mask='{}']".format(self.prefix, self.mask))

    def expected(self):
        return {"n:fwd-list[n:fwd='{}']/n:fwd".format(self.next_hop): self.next_hop}

    @property
    def cidr(self) -> str:
        return str(ipaddress.IPv4Network("{}/{}".format(self.prefix, self.mask)))

    def summary(self):
        return "Static route {} via {}".format(self.cidr, self.next_hop)


# --- YAML loading --------------------------------------------------------------


@dataclass
class ChangeSet:
    """A change request: up to three changes plus optional post-change checks."""

    id: str
    title: str
    changes: List[Change]
    checks: List[Dict[str, Any]] = field(default_factory=list)
    requested_by: str = ""
    source: Optional[Path] = None


def _require(item: Dict[str, Any], key: str, where: str) -> Any:
    if key not in item or item[key] in (None, ""):
        raise ChangeFileError("{}: missing required field '{}'".format(where, key))
    return item[key]


def parse_change(item: Dict[str, Any], index: int) -> Change:
    where = "changes[{}]".format(index)
    if not isinstance(item, dict):
        raise ChangeFileError("{} must be a mapping".format(where))
    kind = _require(item, "type", where)

    if kind == "loopback":
        number = _require(item, "number", where)
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise ChangeFileError("{}: loopback number must be a whole number >= 0".format(where))
        return LoopbackChange(number=number,
                              ip=_ipv4(_require(item, "ip", where), where + ".ip"),
                              mask=_mask(item.get("mask", "255.255.255.255"), where + ".mask"),
                              description=str(item.get("description", "")).strip())
    if kind == "banner_motd":
        text = str(_require(item, "text", where)).strip()
        if len(text) > 200:
            raise ChangeFileError("{}: banner text is limited to 200 characters".format(where))
        return BannerMotdChange(text=text)
    if kind == "static_route":
        prefix = _ipv4(_require(item, "prefix", where), where + ".prefix")
        mask = _mask(_require(item, "mask", where), where + ".mask")
        try:
            ipaddress.IPv4Network("{}/{}".format(prefix, mask), strict=True)
        except ValueError:
            raise ChangeFileError("{}: {} has host bits set for mask {} (did you mean the "
                                  "network address?)".format(where, prefix, mask))
        return StaticRouteChange(prefix=prefix, mask=mask,
                                 next_hop=_next_hop(_require(item, "next_hop", where),
                                                    where + ".next_hop"))
    raise ChangeFileError("{}: unknown change type {!r} (supported: loopback, banner_motd, "
                          "static_route)".format(where, kind))


def parse_change_set(doc: Dict[str, Any], source: Optional[Path] = None) -> ChangeSet:
    if not isinstance(doc, dict):
        raise ChangeFileError("Change file must be a YAML mapping")
    meta = doc.get("change_request") or {}
    items = doc.get("changes")
    if not isinstance(items, list) or not items:
        raise ChangeFileError("Change file needs a non-empty 'changes' list")
    if len(items) > MAX_CHANGES:
        raise ChangeFileError("A change request may contain at most {} changes, found {}"
                              .format(MAX_CHANGES, len(items)))
    changes = [parse_change(item, i) for i, item in enumerate(items)]

    checks = doc.get("verify") or []
    if not isinstance(checks, list):
        raise ChangeFileError("'verify' must be a list")
    for i, check in enumerate(checks):
        if not isinstance(check, dict) or check.get("type") not in SUPPORTED_CHECKS:
            raise ChangeFileError("verify[{}]: type must be one of {}"
                                  .format(i, ", ".join(SUPPORTED_CHECKS)))

    return ChangeSet(id=str(meta.get("id", "CR-UNSET")),
                     title=str(meta.get("title", "Untitled change request")),
                     requested_by=str(meta.get("requested_by", "")),
                     changes=changes, checks=checks, source=source)


def load_change_file(path) -> ChangeSet:
    path = Path(path)
    if not path.is_file():
        raise ChangeFileError("Change file not found: {}".format(path))
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ChangeFileError("{} is not valid YAML: {}".format(path, exc))
    return parse_change_set(doc, source=path)
