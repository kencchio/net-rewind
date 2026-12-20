"""Small XML helpers shared by the NETCONF client, backups and change models."""

from typing import Optional, Union

from lxml import etree

NC_NS = "urn:ietf:params:xml:ns:netconf:base:1.0"
NATIVE_NS = "http://cisco.com/ns/yang/Cisco-IOS-XE-native"
IETF_INTERFACES_NS = "urn:ietf:params:xml:ns:yang:ietf-interfaces"
IETF_ROUTING_NS = "urn:ietf:params:xml:ns:yang:ietf-routing"

#: Prefix map used in XPath expressions throughout the tool.
NSMAP = {"nc": NC_NS, "n": NATIVE_NS, "if": IETF_INTERFACES_NS, "rt": IETF_ROUTING_NS}

OPERATION_ATTR = "{%s}operation" % NC_NS

_PARSER = etree.XMLParser(remove_blank_text=True)


def parse(xml: Union[str, bytes]) -> etree._Element:
    """Parse an XML string, ignoring whitespace-only text between elements."""
    if isinstance(xml, str):
        xml = xml.encode("utf-8")
    return etree.fromstring(xml, parser=_PARSER)


def to_string(element: etree._Element, pretty: bool = True) -> str:
    return etree.tostring(element, pretty_print=pretty, encoding="unicode")


def strip_whitespace(element: etree._Element) -> etree._Element:
    """Remove indentation-only text/tail so two equal trees compare equal."""
    for node in element.iter():
        if node.text is not None and not node.text.strip():
            node.text = None
        if node.tail is not None and not node.tail.strip():
            node.tail = None
    return element


def _unprefixed(element: etree._Element) -> etree._Element:
    """Copy ``element`` so every node uses a default namespace (no prefixes)."""
    qname = etree.QName(element)
    nsmap = {None: qname.namespace} if qname.namespace else None
    clone = etree.Element(element.tag, nsmap=nsmap)
    for key, value in element.attrib.items():
        if key != OPERATION_ATTR:
            clone.set(key, value)
    clone.text = element.text
    for child in element:
        if isinstance(child.tag, str):       # skip comments / processing instructions
            clone.append(_unprefixed(child))
    return clone


def canonical(element: Optional[etree._Element]) -> Optional[str]:
    """Return a canonical (C14N) string for comparing two XML subtrees.

    Namespace prefixes, ``nc:operation`` attributes and indentation do not
    matter; element order and values do.  ``None`` stays ``None`` (the
    section did not exist).
    """
    if element is None:
        return None
    clone = strip_whitespace(_unprefixed(element))
    etree.cleanup_namespaces(clone)
    return etree.tostring(clone, method="c14n").decode("utf-8")


def wrap_config(*native_children: etree._Element) -> str:
    """Wrap one or more ``<native>`` trees in a NETCONF ``<config>`` element."""
    config = etree.Element("{%s}config" % NC_NS, nsmap={None: NC_NS})
    for child in native_children:
        config.append(child)
    return to_string(config, pretty=False)
