"""NetconfClient tests with a mocked ncclient Manager (no device needed)."""

from unittest.mock import MagicMock

import pytest
from lxml import etree
from ncclient.operations import RPCError
from ncclient.transport.errors import AuthenticationError, SSHError

from netrewind.config import DeviceSettings
from netrewind.exceptions import (ChangeRejectedError, DeviceConnectionError,
                                  DeviceLockError, NetRewindError)
from netrewind.netconf_client import NetconfClient

CAPS = ["urn:ietf:params:netconf:base:1.1",
        "urn:ietf:params:netconf:capability:writable-running:1.0",
        "urn:ietf:params:netconf:capability:rollback-on-error:1.0"]


def rpc_error(message="Device refused one or more commands", tag="invalid-value"):
    return RPCError(etree.fromstring(
        '<rpc-error xmlns="urn:ietf:params:xml:ns:netconf:base:1.0">'
        '<error-type>application</error-type><error-tag>{}</error-tag>'
        '<error-severity>error</error-severity><error-message>{}</error-message>'
        '</rpc-error>'.format(tag, message)))


@pytest.fixture
def settings():
    return DeviceSettings(host="10.0.0.1", username="cisco", password="pw")


@pytest.fixture
def mgr():
    manager = MagicMock()
    manager.server_capabilities = CAPS
    manager.session_id = "17"
    return manager


SLEEPS = []


def connect(settings, mgr):
    factory = MagicMock(return_value=mgr)
    client = NetconfClient(settings, manager_factory=factory, sleep=SLEEPS.append)
    return client.connect(), factory


def test_connect_passes_iosxe_device_params(settings, mgr):
    _, factory = connect(settings, mgr)
    kwargs = factory.call_args.kwargs
    assert kwargs["host"] == "10.0.0.1" and kwargs["port"] == 830
    assert kwargs["device_params"] == {"name": "iosxe"}
    assert kwargs["hostkey_verify"] is False


def test_authentication_failure_is_translated(settings):
    factory = MagicMock(side_effect=AuthenticationError("bad"))
    with pytest.raises(DeviceConnectionError, match="Authentication failed"):
        NetconfClient(settings, manager_factory=factory).connect()


def test_unreachable_device_is_translated(settings):
    factory = MagicMock(side_effect=SSHError("no route"))
    with pytest.raises(DeviceConnectionError, match="netconf-yang"):
        NetconfClient(settings, manager_factory=factory).connect()


def test_supports_matches_capability_fragments(settings, mgr):
    client, _ = connect(settings, mgr)
    assert client.supports(":rollback-on-error")
    assert not client.supports(":candidate")


def test_edit_config_requests_rollback_on_error_when_supported(settings, mgr):
    client, _ = connect(settings, mgr)
    client.edit_config("<config/>")
    kwargs = mgr.edit_config.call_args.kwargs
    assert kwargs["error_option"] == "rollback-on-error"
    assert kwargs["target"] == "running"
    assert kwargs["default_operation"] == "merge"


def test_edit_config_without_rollback_on_error_capability(settings, mgr):
    mgr.server_capabilities = CAPS[:2]
    client, _ = connect(settings, mgr)
    client.edit_config("<config/>")
    assert "error_option" not in mgr.edit_config.call_args.kwargs


def test_rpc_error_becomes_change_rejected(settings, mgr):
    mgr.edit_config.side_effect = rpc_error()
    client, _ = connect(settings, mgr)
    with pytest.raises(ChangeRejectedError) as info:
        client.edit_config("<config/>")
    assert "refused" in str(info.value)
    assert info.value.error_tag == "invalid-value"


def test_get_config_uses_subtree_filter(settings, mgr):
    client, _ = connect(settings, mgr)
    client.get_config("<native/>")
    mgr.get_config.assert_called_once_with(source="running", filter=("subtree", "<native/>"))


def test_locked_releases_lock_even_on_error(settings, mgr):
    client, _ = connect(settings, mgr)
    with pytest.raises(RuntimeError):
        with client.locked():
            raise RuntimeError("boom")
    mgr.lock.assert_called_once_with(target="running")
    mgr.unlock.assert_called_once_with(target="running")


def test_lock_denied_raises_device_lock_error_after_retries(settings, mgr):
    mgr.lock.side_effect = rpc_error("lock is already held", "lock-denied")
    client, _ = connect(settings, mgr)
    SLEEPS.clear()
    with pytest.raises(DeviceLockError, match="after 3 attempts"):
        with client.locked():
            pass
    assert mgr.lock.call_count == 3 and SLEEPS == [5.0, 5.0]
    mgr.unlock.assert_not_called()


def test_lock_retry_succeeds_when_other_session_lets_go(settings, mgr):
    mgr.lock.side_effect = [rpc_error("held", "lock-denied"), None]
    client, _ = connect(settings, mgr)
    with client.locked():
        pass
    assert mgr.lock.call_count == 2
    mgr.unlock.assert_called_once_with(target="running")


CANDIDATE_CAPS = [CAPS[0], "urn:ietf:params:netconf:capability:candidate:1.0",
                  CAPS[2]]


def test_candidate_mode_edits_candidate_and_commits(settings, mgr):
    mgr.server_capabilities = CANDIDATE_CAPS
    client, _ = connect(settings, mgr)
    assert client.edit_target == "candidate"
    client.edit_config("<config/>")
    assert mgr.edit_config.call_args.kwargs["target"] == "candidate"
    mgr.commit.assert_called_once_with()


def test_candidate_mode_discards_rejected_edit(settings, mgr):
    mgr.server_capabilities = CANDIDATE_CAPS
    mgr.edit_config.side_effect = rpc_error()
    client, _ = connect(settings, mgr)
    with pytest.raises(ChangeRejectedError):
        client.edit_config("<config/>")
    mgr.discard_changes.assert_called_once_with()
    mgr.commit.assert_not_called()


def test_candidate_mode_locks_both_datastores(settings, mgr):
    mgr.server_capabilities = CANDIDATE_CAPS
    client, _ = connect(settings, mgr)
    with client.locked():
        pass
    assert [c.kwargs["target"] for c in mgr.lock.call_args_list] == ["running", "candidate"]
    assert [c.kwargs["target"] for c in mgr.unlock.call_args_list] == ["candidate", "running"]


def test_device_that_cannot_be_edited_is_refused(settings, mgr):
    mgr.server_capabilities = [CAPS[0]]
    client, _ = connect(settings, mgr)
    with pytest.raises(NetRewindError, match="neither"):
        client.edit_target  # noqa: B018


def test_close_ignores_errors(settings, mgr):
    mgr.close_session.side_effect = SSHError("gone")
    client, _ = connect(settings, mgr)
    client.close()
    with pytest.raises(DeviceConnectionError):
        client.manager  # noqa: B018 - session is closed
