"""Post-change health checks read from operational state over NETCONF ``<get>``.

A configuration change can be *accepted* by the device and still be *wrong*:
a static route whose next hop is unreachable is stored in the running-config
but never installed in the routing table.  These checks catch that class of
failure and trigger a rollback.

Each check returns PASS, FAIL or UNKNOWN.  UNKNOWN means the device returned
no operational data at all for that model; it is reported as a warning and
does not trigger a rollback.  (We do not rely on the capabilities in the
NETCONF <hello>: since IOS XE 17.7 YANG 1.1 modules are listed only in the
YANG library, so a supported model can be missing from the hello.)
"""

import ipaddress
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List

from netrewind.exceptions import ChangeFileError, ChangeRejectedError
from netrewind.xmlutil import IETF_INTERFACES_NS, IETF_ROUTING_NS

log = logging.getLogger(__name__)

PASS, FAIL, UNKNOWN = "PASS", "FAIL", "UNKNOWN"


@dataclass
class CheckResult:
    name: str
    status: str
    detail: str

    def to_dict(self) -> Dict[str, str]:
        return {"name": self.name, "status": self.status, "detail": self.detail}


class HealthCheck:
    name = "check"

    def probe(self, client) -> CheckResult:
        raise NotImplementedError

    def run(self, client, attempts: int = 3, delay: float = 2.0,
            sleep: Callable[[float], None] = time.sleep) -> CheckResult:
        """Run the check, retrying a FAIL a few times to allow for convergence."""
        result = CheckResult(self.name, UNKNOWN, "not run")
        for attempt in range(1, attempts + 1):
            try:
                result = self.probe(client)
            except ChangeRejectedError as exc:
                return CheckResult(self.name, UNKNOWN, "device refused the query: {}".format(exc))
            if result.status != FAIL or attempt == attempts:
                break
            log.info("%s failed (attempt %d/%d), retrying in %.0fs",
                     self.name, attempt, attempts, delay)
            sleep(delay)
        return result


def _first_with_data(client, filters: List[str], xpath: str):
    """Try each subtree filter in turn; return the nodes found by ``xpath`` in the
    first reply that has any.  IOS XE before 17.18 answers the legacy ``*-state``
    trees, newer releases the NMDA trees, so we ask for both."""
    for flt in filters:
        try:
            nodes = client.get(flt).xpath(xpath)
        except ChangeRejectedError:
            continue      # model not implemented on this release - try the next one
        if nodes:
            return nodes
    return []


def _child_text(element, local_name: str):
    found = element.xpath("*[local-name()='{}']/text()".format(local_name))
    return found[0].strip() if found else None


class InterfaceUpCheck(HealthCheck):
    FILTERS = [
        '<interfaces-state xmlns="{0}"><interface><name/><oper-status/></interface>'
        '</interfaces-state>'.format(IETF_INTERFACES_NS),
        '<interfaces xmlns="{0}"><interface><name/><oper-status/></interface>'
        '</interfaces>'.format(IETF_INTERFACES_NS),
    ]

    def __init__(self, interface: str):
        self.interface = interface
        self.name = "{} is up".format(interface)

    def probe(self, client):
        entries = _first_with_data(client, self.FILTERS, "//*[local-name()='interface']")
        if not entries:
            return CheckResult(self.name, UNKNOWN, "device returned no interface state")
        for entry in entries:
            if _child_text(entry, "name") == self.interface:
                status = _child_text(entry, "oper-status") or "unknown"
                if status == "up":
                    return CheckResult(self.name, PASS, "oper-status up")
                return CheckResult(self.name, FAIL, "oper-status {}".format(status))
        return CheckResult(self.name, FAIL, "{} does not exist".format(self.interface))


class RouteInstalledCheck(HealthCheck):
    FILTERS = [
        '<routing-state xmlns="{0}"><routing-instance><ribs><rib><routes/></rib></ribs>'
        '</routing-instance></routing-state>'.format(IETF_ROUTING_NS),
        '<routing xmlns="{0}"><ribs><rib><routes/></rib></ribs></routing>'.format(
            IETF_ROUTING_NS),
    ]
    #: destination-prefix lives in an augmenting namespace on real devices, so
    #: match on the local name only.
    XPATH = "//*[local-name()='route']/*[local-name()='destination-prefix']/text()"

    def __init__(self, prefix: str):
        self.prefix = str(ipaddress.IPv4Network(prefix))
        self.name = "route {} in RIB".format(self.prefix)

    def probe(self, client):
        prefixes = [p.strip() for p in _first_with_data(client, self.FILTERS, self.XPATH)]
        if not prefixes:
            return CheckResult(self.name, UNKNOWN, "device returned no routing table")
        if self.prefix in prefixes:
            return CheckResult(self.name, PASS, "installed in routing table")
        return CheckResult(self.name, FAIL,
                           "not installed in routing table (is the next hop reachable?)")


def build_checks(specs: List[Dict[str, Any]]) -> List[HealthCheck]:
    """Turn the ``verify:`` list of a change file into check objects."""
    checks: List[HealthCheck] = []
    for i, spec in enumerate(specs):
        try:
            if spec["type"] == "interface_up":
                checks.append(InterfaceUpCheck(str(spec["interface"])))
            elif spec["type"] == "route_installed":
                checks.append(RouteInstalledCheck(str(spec["prefix"])))
            else:
                raise ChangeFileError("verify[{}]: unknown type {!r}".format(i, spec["type"]))
        except KeyError as exc:
            raise ChangeFileError("verify[{}]: missing field {}".format(i, exc))
        except ValueError as exc:
            raise ChangeFileError("verify[{}]: {}".format(i, exc))
    return checks
