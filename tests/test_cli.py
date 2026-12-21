import pytest
from typer.testing import CliRunner

from netrewind.cli import app

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("NETREWIND_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setenv("NETREWIND_LOG_DIR", str(tmp_path / "logs"))
    for var in ("WEBEX_BOT_TOKEN", "WEBEX_ROOM_ID", "NETREWIND_MOCK"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def invoke(*args):
    return runner.invoke(app, ["--env-file", "nonexistent.env"] + list(args))


def test_version():
    assert "NetRewind" in invoke("--version").output


def test_missing_settings_gives_helpful_error(monkeypatch):
    monkeypatch.delenv("NETCONF_HOST", raising=False)
    result = invoke("check")
    assert result.exit_code == 1 and "NETCONF_HOST" in result.output
    assert "--mock" in result.output


def test_check_against_mock():
    result = invoke("--mock", "check")
    assert result.exit_code == 0
    assert ":rollback-on-error" in result.output and "Webex not configured" in result.output


def test_backup_against_mock(isolated):
    result = invoke("--mock", "backup", "--label", "pre")
    assert result.exit_code == 0
    assert list((isolated / "backups").glob("*_pre.xml"))


def test_plan_shows_payloads():
    result = invoke("plan", "changes/demo_success.yaml", "--xml")
    assert result.exit_code == 0
    assert "Loopback8101" in result.output and "edit-config payload" in result.output


def test_plan_reports_invalid_file(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("changes:\n  - type: vlan\n")
    result = invoke("plan", str(bad))
    assert result.exit_code == 1 and "unknown change type" in result.output


@pytest.mark.parametrize("change_file, code, outcome", [
    ("changes/demo_success.yaml", 0, "SUCCESS"),
    ("changes/demo_fail_device_reject.yaml", 2, "ROLLED_BACK"),
    ("changes/demo_fail_verification.yaml", 2, "ROLLED_BACK"),
])
def test_apply_demo_files(change_file, code, outcome):
    result = invoke("--mock", "apply", change_file, "--yes")
    assert result.exit_code == code, result.output
    assert outcome in result.output


def test_apply_asks_for_confirmation():
    result = runner.invoke(app, ["--env-file", "x", "--mock", "apply",
                                 "changes/demo_success.yaml"], input="n\n")
    assert result.exit_code == 1 and "Backed up" not in result.output


def test_history_after_runs():
    assert "No change runs" in invoke("--mock", "history").output
    invoke("--mock", "apply", "changes/demo_fail_device_reject.yaml", "-y")
    result = invoke("--mock", "history")
    assert "CR-1002" in result.output and "ROLLED_BACK" in result.output


def test_notify_test_requires_webex_settings():
    result = invoke("--mock", "notify-test")
    assert result.exit_code == 1 and "WEBEX_BOT_TOKEN" in result.output
