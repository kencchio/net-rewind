"""Engine tests: the backup -> apply -> verify -> rollback flow on the fake device."""

from unittest.mock import MagicMock

import pytest

from netrewind import engine as eng
from netrewind.changes import parse_change_set
from netrewind.exceptions import WebexError
from netrewind.history import ChangeHistory
from netrewind.xmlutil import canonical

pytestmark = pytest.mark.integration

LOOP = {"type": "loopback", "number": 100, "ip": "10.100.100.1"}
BANNER = {"type": "banner_motd", "text": "new banner"}
GOOD_ROUTE = {"type": "static_route", "prefix": "10.200.0.0", "mask": "255.255.255.0",
              "next_hop": "10.10.20.254"}
SELF_ROUTE = dict(GOOD_ROUTE, next_hop="10.10.20.48")
DEAD_ROUTE = dict(GOOD_ROUTE, next_hop="172.16.99.1")
CHECKS = [{"type": "interface_up", "interface": "Loopback100"},
          {"type": "route_installed", "prefix": "10.200.0.0/24"}]


def run(client, tmp_path, *changes, checks=None, notifier=None, events=None):
    cs = parse_change_set({"change_request": {"id": "CR-T", "title": "test"},
                           "changes": list(changes), "verify": checks or []})
    engine = eng.ChangeEngine(client, cs, tmp_path / "backups", notifier=notifier,
                              history=ChangeHistory(tmp_path / "logs"),
                              on_event=(lambda s, m, d: events.append(s)) if events is not None
                              else None, check_delay=0)
    return engine.run()


def test_success_keeps_changes(client, device, tmp_path):
    report = run(client, tmp_path, LOOP, BANNER, GOOD_ROUTE, checks=CHECKS)
    assert report.outcome == eng.SUCCESS
    assert [s.status for s in report.steps] == [eng.APPLIED] * 3
    assert device.config_text("n:native/n:banner/n:motd/n:banner") == "new banner"
    assert report.backup.path.exists()
    assert not device.locked_by_us


def test_device_rejection_rolls_back_everything(client, device, tmp_path):
    before = canonical(device.running)
    report = run(client, tmp_path, LOOP, BANNER, SELF_ROUTE)
    assert report.outcome == eng.ROLLED_BACK and report.rollback_verified
    assert [s.status for s in report.steps] == [eng.RESTORED, eng.RESTORED, eng.REJECTED]
    assert "rejected by device" in report.error
    assert canonical(device.running) == before
    assert "identical to backup" in report.rollback_detail


def test_failed_health_check_rolls_back(client, device, tmp_path):
    before = canonical(device.running)
    report = run(client, tmp_path, LOOP, BANNER, DEAD_ROUTE,
                 checks=[{"type": "route_installed", "prefix": "10.200.0.0/24"}])
    assert report.outcome == eng.ROLLED_BACK
    assert report.checks[0].status == "FAIL"
    assert canonical(device.running) == before


def test_first_change_rejected_nothing_else_attempted(client, device, tmp_path):
    bad_loop = dict(LOOP, ip="10.10.20.200")          # overlaps GigabitEthernet1
    report = run(client, tmp_path, bad_loop, BANNER)
    assert report.outcome == eng.ROLLED_BACK
    assert [s.status for s in report.steps] == [eng.REJECTED, eng.NOT_RUN]


def test_existing_section_is_restored_not_deleted(client, device, tmp_path):
    run(client, tmp_path, LOOP)                          # Loopback100 now exists
    before = canonical(device.running)
    changed_loop = dict(LOOP, ip="10.100.100.2")
    report = run(client, tmp_path, changed_loop, SELF_ROUTE)
    assert report.outcome == eng.ROLLED_BACK
    assert canonical(device.running) == before
    assert device.config_text(
        "n:native/n:interface/n:Loopback[n:name='100']/n:ip/n:address/n:primary/n:address"
    ) == "10.100.100.1"


def test_rollback_failure_is_reported(client, device, tmp_path):
    device.fail_edits_containing = 'operation="remove"'
    report = run(client, tmp_path, LOOP, SELF_ROUTE)
    assert report.outcome == eng.ROLLBACK_FAILED
    assert "manual action required" in report.rollback_detail
    assert not report.rollback_verified


def test_lock_held_elsewhere_aborts_without_changes(client, device, tmp_path):
    device.locked_by_other = True
    before = canonical(device.running)
    report = run(client, tmp_path, LOOP)
    assert report.outcome == eng.ABORTED and "lock" in report.error.lower()
    assert report.backup is None
    assert canonical(device.running) == before


def test_device_that_cannot_be_edited_aborts(client, device, tmp_path):
    device.capabilities = [c for c in device.capabilities if "writable-running" not in c]
    report = run(client, tmp_path, LOOP)
    assert report.outcome == eng.ABORTED and "neither" in report.error


def test_candidate_mode_success_and_rollback(client, device, tmp_path):
    """Someone enabled the candidate datastore on the shared sandbox."""
    device.candidate_mode = True
    before = canonical(device.running)
    report = run(client, tmp_path, LOOP, BANNER, SELF_ROUTE)
    assert report.outcome == eng.ROLLED_BACK and report.rollback_verified
    assert canonical(device.running) == before
    report = run(client, tmp_path, LOOP, BANNER, GOOD_ROUTE, checks=CHECKS)
    assert report.outcome == eng.SUCCESS
    assert device.config_text("n:native/n:banner/n:motd/n:banner") == "new banner"


def test_lock_briefly_held_by_another_user_is_retried(client, device, tmp_path):
    device.lock_denials = 2
    assert run(client, tmp_path, LOOP).outcome == eng.SUCCESS


def test_works_on_nmda_only_device(client, device, tmp_path):
    device.nmda = True
    report = run(client, tmp_path, LOOP, BANNER, GOOD_ROUTE, checks=CHECKS)
    assert report.outcome == eng.SUCCESS
    assert [c.status for c in report.checks] == ["PASS", "PASS"]


def test_notifier_receives_incident_and_history_written(client, tmp_path):
    notifier = MagicMock()
    report = run(client, tmp_path, LOOP, SELF_ROUTE, notifier=notifier)
    markdown = notifier.send_markdown.call_args.args[0]
    assert "INCIDENT" in markdown and "CR-T" in markdown
    assert report.notified
    history = ChangeHistory(tmp_path / "logs").recent()
    assert history[0]["outcome"] == eng.ROLLED_BACK


def test_webex_failure_does_not_break_the_run(client, tmp_path):
    notifier = MagicMock()
    notifier.send_markdown.side_effect = WebexError("down")
    events = []
    report = run(client, tmp_path, LOOP, notifier=notifier, events=events)
    assert report.outcome == eng.SUCCESS and not report.notified
    assert "notify_failed" in events and "history" in events


def test_event_order(client, tmp_path):
    events = []
    run(client, tmp_path, LOOP, SELF_ROUTE, events=events)
    for earlier, later in [("lock", "backup"), ("backup", "apply"), ("rejected", "rollback"),
                           ("rollback_done", "unlock")]:
        assert events.index(earlier) < events.index(later)


def test_report_serialises(client, tmp_path):
    data = run(client, tmp_path, LOOP).to_dict()
    assert data["outcome"] == "SUCCESS" and data["backup"]["sha256"]
    assert data["steps"][0]["type"] == "loopback"
