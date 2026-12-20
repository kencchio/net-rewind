"""End-to-end: the same demo files used in the video, run through the CLI
against the mock device, must leave the device exactly as it was whenever a
rollback happens.  Jenkins runs these on every push."""

import json

import pytest
import responses
from typer.testing import CliRunner

from netrewind import cli
from netrewind.mock_device import MockDevice
from netrewind.webex import WEBEX_API
from netrewind.xmlutil import canonical

pytestmark = pytest.mark.integration


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("NETREWIND_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("NETREWIND_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("WEBEX_BOT_TOKEN", "tok")
    monkeypatch.setenv("WEBEX_ROOM_ID", "room")
    return tmp_path


@pytest.fixture
def device(monkeypatch):
    """Share one fake device between CLI invocations so state carries over."""
    shared = MockDevice()
    monkeypatch.setattr("netrewind.mock_device.MockDevice", lambda: shared)
    return shared


def apply(change_file):
    return CliRunner().invoke(cli.app, ["--env-file", "none", "--mock", "apply", change_file,
                                        "-y"])


@responses.activate
def test_full_demo_sequence(env, device):
    responses.add(responses.POST, WEBEX_API + "/messages", json={"id": "m"})
    original = canonical(device.running)

    assert apply("changes/demo_success.yaml").exit_code == 0
    after_success = canonical(device.running)
    assert after_success != original

    for failing in ("changes/demo_fail_device_reject.yaml", "changes/demo_fail_verification.yaml"):
        result = apply(failing)
        assert result.exit_code == 2, result.output
        assert canonical(device.running) == after_success   # exactly as before this run

    bodies = [json.loads(c.request.body)["markdown"] for c in responses.calls]
    assert len(bodies) == 3
    assert "successfully" in bodies[0]
    assert all("INCIDENT" in b and "verified" in b for b in bodies[1:])

    reports = sorted((env / "logs" / "reports").glob("*.json"))
    assert [json.loads(p.read_text())["outcome"] for p in reports].count("ROLLED_BACK") == 2


def test_unreachable_device_exits_cleanly(env, device):
    device.reachable = False
    result = apply("changes/demo_success.yaml")
    assert result.exit_code == 1 and "Cannot reach" in result.output
