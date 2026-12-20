"""Thin, testable wrapper around ncclient.

Why a wrapper?
* it converts ncclient's many exception types into the tool's own exceptions,
* it applies ``rollback-on-error`` automatically when the device supports it,
* it edits ``running`` directly, or ``candidate`` + ``<commit>`` if that is all
  the device allows (a shared DevNet sandbox can be switched by any user),
* it retries a lock another session is holding for a moment,
* it lets tests (and ``--mock`` mode) swap the real SSH connection for a
  fake device by passing a different ``manager_factory``.
"""

import logging
import time
from contextlib import contextmanager
from typing import Callable, Iterator, List, Optional

from lxml import etree
from ncclient import manager as nc_manager
from ncclient.operations import RPCError
from ncclient.operations.errors import TimeoutExpiredError
from ncclient.transport.errors import AuthenticationError, SSHError, TransportError

from netrewind.config import DeviceSettings
from netrewind.exceptions import (ChangeRejectedError, DeviceConnectionError,
                                  DeviceLockError, NetRewindError)

log = logging.getLogger(__name__)

CAP_WRITABLE_RUNNING = ":writable-running"
CAP_ROLLBACK_ON_ERROR = ":rollback-on-error"
CAP_CANDIDATE = ":candidate"
CAP_VALIDATE = ":validate"

ManagerFactory = Callable[..., object]


class NetconfClient:
    """One NETCONF session to one device.  Use it as a context manager::

        with NetconfClient(settings.device) as client:
            data = client.get_config()
    """

    def __init__(self, settings: DeviceSettings,
                 manager_factory: Optional[ManagerFactory] = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.settings = settings
        self._factory = manager_factory or nc_manager.connect
        self._sleep = sleep
        self._mgr = None

    # -- session ------------------------------------------------------------
    def connect(self) -> "NetconfClient":
        s = self.settings
        log.info("Opening NETCONF session to %s:%s as %s", s.host, s.port, s.username)
        try:
            self._mgr = self._factory(
                host=s.host,
                port=s.port,
                username=s.username,
                password=s.password,
                hostkey_verify=s.hostkey_verify,
                timeout=s.timeout,
                device_params={"name": "iosxe"},
                allow_agent=False,
                look_for_keys=False,
            )
        except AuthenticationError as exc:
            raise DeviceConnectionError(
                "Authentication failed for {}@{}: check NETCONF_USERNAME/PASSWORD"
                .format(s.username, s.host)) from exc
        except (SSHError, TransportError, OSError) as exc:
            raise DeviceConnectionError("Cannot reach {}:{} over NETCONF ({}). Is "
                                        "'netconf-yang' enabled on the router?"
                                        .format(s.host, s.port, exc)) from exc
        return self

    def close(self) -> None:
        if self._mgr is not None:
            try:
                self._mgr.close_session()
            except Exception:  # noqa: BLE001 - closing must never mask the real error
                log.debug("Ignoring error while closing NETCONF session", exc_info=True)
            self._mgr = None

    def __enter__(self) -> "NetconfClient":
        return self.connect()

    def __exit__(self, *exc_info) -> None:
        self.close()

    @property
    def manager(self):
        if self._mgr is None:
            raise DeviceConnectionError("NETCONF session is not open")
        return self._mgr

    # -- capabilities ---------------------------------------------------------
    @property
    def capabilities(self) -> List[str]:
        return list(self.manager.server_capabilities)

    @property
    def session_id(self) -> Optional[str]:
        return getattr(self.manager, "session_id", None)

    def supports(self, capability: str) -> bool:
        """True if any advertised capability URI contains ``capability``.

        Works for base capabilities (``":rollback-on-error"``) and for YANG
        modules (``"ietf-routing"``).
        """
        return any(capability in uri for uri in self.capabilities)

    # -- reads ----------------------------------------------------------------
    def get_config(self, filter_xml: Optional[str] = None,
                   source: str = "running") -> etree._Element:
        """Return the ``<data>`` element of a ``<get-config>`` reply."""
        kwargs = {"source": source}
        if filter_xml:
            kwargs["filter"] = ("subtree", filter_xml)
        reply = self._call(self.manager.get_config, **kwargs)
        return reply.data_ele

    def get(self, filter_xml: str) -> etree._Element:
        """Return the ``<data>`` element of a ``<get>`` (operational state)."""
        reply = self._call(self.manager.get, filter=("subtree", filter_xml))
        return reply.data_ele

    # -- writes ---------------------------------------------------------------
    @property
    def edit_target(self) -> str:
        """The datastore edits go to: ``running`` (the IOS XE default) or ``candidate``.

        IOS XE edits ``running`` directly unless somebody has enabled
        ``netconf-yang feature candidate-datastore``.  On a shared DevNet sandbox
        every user is an administrator, so we cannot assume either: if
        ``:writable-running`` is gone we edit ``candidate`` and ``<commit>``.
        """
        if self.supports(CAP_WRITABLE_RUNNING):
            return "running"
        if self.supports(CAP_CANDIDATE):
            return "candidate"
        raise NetRewindError("Device advertises neither :writable-running nor :candidate - "
                             "its configuration cannot be changed over NETCONF")

    def edit_config(self, config_xml: str) -> None:
        """Send ``<edit-config>``; raise :class:`ChangeRejectedError` on rpc-error.

        If the device advertises ``:rollback-on-error`` we ask for it, so a
        half-applied edit is undone by the device itself before we even start
        our own rollback.  In candidate mode the edit is committed straight
        away, or discarded if the device refuses it.
        """
        target = self.edit_target
        kwargs = {"config": config_xml, "target": target, "default_operation": "merge"}
        if self.supports(CAP_ROLLBACK_ON_ERROR):
            kwargs["error_option"] = "rollback-on-error"
        if target == "running":
            self._call(self.manager.edit_config, **kwargs)
            return
        try:
            self._call(self.manager.edit_config, **kwargs)
            self._call(self.manager.commit)
        except ChangeRejectedError:
            try:
                self.manager.discard_changes()
            except Exception:  # noqa: BLE001 - keep the original error
                log.warning("discard-changes failed", exc_info=True)
            raise

    @contextmanager
    def locked(self, attempts: int = 3, delay: float = 5.0) -> Iterator[None]:
        """Hold exclusive NETCONF locks so nobody else changes the device mid-change.

        On a shared sandbox another user may hold the lock for a moment, so a
        refused lock is retried a few times before giving up.
        """
        targets = ["running"] + (["candidate"] if self.edit_target == "candidate" else [])
        held = []
        try:
            for target in targets:
                self._lock(target, attempts, delay)
                held.append(target)
            yield
        finally:
            for target in reversed(held):
                try:
                    self.manager.unlock(target=target)
                    log.info("Unlocked %s datastore", target)
                except Exception:  # noqa: BLE001
                    log.warning("Failed to unlock %s datastore", target, exc_info=True)

    def _lock(self, target: str, attempts: int, delay: float) -> None:
        for attempt in range(1, attempts + 1):
            try:
                self.manager.lock(target=target)
                log.info("Locked %s datastore", target)
                return
            except RPCError as exc:
                if attempt == attempts:
                    raise DeviceLockError(
                        "Could not lock the {} datastore after {} attempts: {}. Another "
                        "session is changing the device - try again in a minute."
                        .format(target, attempts, exc.message)) from exc
                log.warning("Lock on %s refused (attempt %d/%d), retrying in %.0fs",
                            target, attempt, attempts, delay)
                self._sleep(delay)

    # -- internals ------------------------------------------------------------
    def _call(self, method, **kwargs):
        try:
            return method(**kwargs)
        except RPCError as exc:
            message = (exc.message or str(exc)).strip()
            raise ChangeRejectedError(message, error_tag=exc.tag,
                                      error_path=getattr(exc, "path", None)) from exc
        except TimeoutExpiredError as exc:
            raise DeviceConnectionError("Device did not answer in time: {}".format(exc)) from exc
        except (SSHError, TransportError) as exc:
            raise DeviceConnectionError("NETCONF session dropped: {}".format(exc)) from exc
