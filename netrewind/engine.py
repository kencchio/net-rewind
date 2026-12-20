"""The change engine: backup -> apply -> verify -> (rollback) -> log.

Transaction flow (all inside one NETCONF session holding a lock on
``running`` so no other session can change the device half-way):

1. **Pre-flight** - work out where edits go (``running``, or ``candidate`` +
   commit if that is all the device allows).
2. **Lock** the configuration (retrying if another session holds it).
3. **Backup** the running-config to disk (SHA-256 checksummed).
4. **Apply** each change in order with ``<edit-config>``
   (``error-option rollback-on-error`` when supported), then **read back**
   its section and compare with the intended values.
5. **Health checks** from the change file (interface up, route in RIB).
6. On any failure: **rollback** every touched section, newest first -
   ``replace`` it with the backed-up copy, or ``remove`` it if it did not
   exist before - then **verify** each section matches the backup exactly.
7. **Unlock**, write the local history, post the result to **Webex**.
"""

import getpass
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from netrewind.backup import NATIVE_FILTER, Backup, take_backup
from netrewind.changes import Change, ChangeSet
from netrewind.exceptions import (ChangeRejectedError, DeviceConnectionError,
                                  DeviceLockError, NetRewindError, WebexError)
from netrewind.netconf_client import CAP_ROLLBACK_ON_ERROR
from netrewind.verify import FAIL, UNKNOWN, CheckResult, HealthCheck, build_checks
from netrewind.xmlutil import canonical

log = logging.getLogger(__name__)

# Run outcomes
SUCCESS = "SUCCESS"
ROLLED_BACK = "ROLLED_BACK"
ROLLBACK_FAILED = "ROLLBACK_FAILED"
ABORTED = "ABORTED"

# Step statuses
APPLIED = "APPLIED"
REJECTED = "REJECTED"
VERIFY_FAILED = "VERIFY_FAILED"
NOT_RUN = "NOT_RUN"
RESTORED = "RESTORED"
RESTORE_FAILED = "RESTORE_FAILED"

EventCallback = Callable[[str, str, Dict[str, Any]], None]


@dataclass
class StepResult:
    index: int
    change: Change
    status: str = NOT_RUN
    detail: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {"index": self.index, "type": self.change.kind, "change": self.change.summary(),
                "status": self.status, "detail": self.detail}


@dataclass
class RunReport:
    run_id: str
    change_set: ChangeSet
    host: str
    started_at: datetime
    operator: str = ""
    hostname: Optional[str] = None
    session_id: Optional[str] = None
    finished_at: Optional[datetime] = None
    outcome: str = ABORTED
    backup: Optional[Backup] = None
    steps: List[StepResult] = field(default_factory=list)
    checks: List[CheckResult] = field(default_factory=list)
    rollback_performed: bool = False
    rollback_verified: bool = False
    rollback_detail: str = ""
    error: Optional[str] = None
    notified: bool = False

    @property
    def duration_s(self) -> float:
        end = self.finished_at or datetime.now(timezone.utc)
        return round((end - self.started_at).total_seconds(), 2)

    def to_dict(self) -> Dict[str, Any]:
        cs = self.change_set
        return {
            "run_id": self.run_id,
            "change_request": {"id": cs.id, "title": cs.title, "requested_by": cs.requested_by,
                               "source": str(cs.source) if cs.source else None},
            "device": {"host": self.host, "hostname": self.hostname,
                       "session_id": self.session_id},
            "operator": self.operator,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "duration_s": self.duration_s,
            "outcome": self.outcome,
            "backup": ({"file": self.backup.path.name if self.backup.path else None,
                        "path": str(self.backup.path) if self.backup.path else None,
                        "sha256": self.backup.sha256} if self.backup else None),
            "steps": [s.to_dict() for s in self.steps],
            "checks": [c.to_dict() for c in self.checks],
            "rollback": {"performed": self.rollback_performed,
                         "verified": self.rollback_verified, "detail": self.rollback_detail},
            "error": self.error,
            "notified": self.notified,
        }


def _operator() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001 - e.g. no user in a CI container
        return "unknown"


class ChangeEngine:
    """Runs one :class:`ChangeSet` against one connected :class:`NetconfClient`."""

    def __init__(self, client, change_set: ChangeSet, backup_dir, notifier=None, history=None,
                 on_event: Optional[EventCallback] = None,
                 checks: Optional[List[HealthCheck]] = None,
                 check_attempts: int = 3, check_delay: float = 2.0,
                 sleep: Callable[[float], None] = time.sleep):
        self.client = client
        self.change_set = change_set
        self.backup_dir = backup_dir
        self.notifier = notifier
        self.history = history
        self.on_event = on_event
        self.checks = checks if checks is not None else build_checks(change_set.checks)
        self.check_attempts = check_attempts
        self.check_delay = check_delay
        self._sleep = sleep

    # -- public ----------------------------------------------------------------
    def run(self) -> RunReport:
        started = datetime.now(timezone.utc)
        report = RunReport(
            run_id="{}-{}".format(started.strftime("%Y%m%dT%H%M%SZ"), self.change_set.id),
            change_set=self.change_set, host=self.client.settings.host,
            started_at=started, operator=_operator(),
            steps=[StepResult(i + 1, c) for i, c in enumerate(self.change_set.changes)])
        try:
            self._preflight(report)
            with self.client.locked():
                self._emit("lock", "Locked the configuration (no other session can change it)")
                self._transaction(report)
            self._emit("unlock", "Released the configuration lock")
        except (DeviceLockError, DeviceConnectionError, NetRewindError, OSError) as exc:
            # Something broke outside the normal apply/rollback path (lock refused,
            # session dropped, backup could not be written...).
            report.error = str(exc)
            if self._anything_applied(report) and not report.rollback_verified:
                report.outcome = ROLLBACK_FAILED
                report.rollback_detail = ("session failed after changes were applied - "
                                          "restore manually from backup")
            self._emit("error", str(exc), level="error")
        finally:
            report.finished_at = datetime.now(timezone.utc)
            self._record(report)
        return report

    # -- stages ----------------------------------------------------------------
    def _preflight(self, report: RunReport) -> None:
        report.session_id = self.client.session_id
        target = self.client.edit_target      # raises if the device cannot be edited
        self._emit("preflight", "Connected (session {}), edits go to {}{}, rollback-on-error {}"
                   .format(report.session_id, target,
                           " + commit" if target == "candidate" else "",
                           "supported" if self.client.supports(CAP_ROLLBACK_ON_ERROR)
                           else "NOT supported"))

    def _transaction(self, report: RunReport) -> None:
        report.backup = take_backup(self.client, self.backup_dir, label=self.change_set.id)
        report.hostname = report.backup.hostname
        self._emit("backup", "Backed up running-config to {}".format(report.backup.path),
                   path=str(report.backup.path), sha256=report.backup.sha256)

        failure = self._apply_changes(report)
        if failure is None:
            failure = self._run_checks(report)

        if failure is None:
            report.outcome = SUCCESS
            self._emit("done", "All {} changes applied and verified".format(len(report.steps)),
                       level="success")
            return

        report.error = failure
        self._emit("rollback", "Failure detected - rolling back: {}".format(failure),
                   level="warning")
        self._rollback(report)

    def _apply_changes(self, report: RunReport) -> Optional[str]:
        for step in report.steps:
            change = step.change
            self._emit("apply", "Change {}/{}: {}".format(step.index, len(report.steps),
                                                          change.summary()), index=step.index)
            try:
                self.client.edit_config(change.config_xml())
            except ChangeRejectedError as exc:
                step.status, step.detail = REJECTED, str(exc)
                self._emit("rejected", "Device rejected change {}: {}".format(step.index, exc),
                           level="error", index=step.index)
                return "change {} ({}) rejected by device: {}".format(
                    step.index, change.summary(), exc)

            problems = change.readback_problems(self.client.get_config(change.filter_xml()))
            if problems:
                step.status, step.detail = VERIFY_FAILED, "; ".join(problems)
                self._emit("verify_failed", step.detail, level="error", index=step.index)
                return "change {} did not read back as expected: {}".format(
                    step.index, step.detail)
            step.status = APPLIED
            self._emit("applied", "Change {} applied and read back OK".format(step.index),
                       level="success", index=step.index)
        return None

    def _run_checks(self, report: RunReport) -> Optional[str]:
        for check in self.checks:
            self._emit("check", "Health check: {}".format(check.name))
            result = check.run(self.client, attempts=self.check_attempts,
                               delay=self.check_delay, sleep=self._sleep)
            report.checks.append(result)
            level = {FAIL: "error", UNKNOWN: "warning"}.get(result.status, "success")
            self._emit("check_result", "{}: {} ({})".format(result.status, check.name,
                                                            result.detail), level=level)
            if result.status == FAIL:
                return "health check failed: {} - {}".format(check.name, result.detail)
        return None

    def _rollback(self, report: RunReport) -> None:
        report.rollback_performed = True
        touched = [s for s in report.steps if s.status != NOT_RUN]
        errors = []
        for step in reversed(touched):
            change = step.change
            original = report.backup.find(change.target_xpath)
            payload = (change.restore_xml(original) if original is not None
                       else change.removal_xml())
            action = "restore original" if original is not None else "remove new"
            try:
                self.client.edit_config(payload)
                current = change.find_section(self.client.get_config(change.filter_xml()))
                if canonical(current) != canonical(original):
                    raise NetRewindError("section still differs from backup after restore")
                step.status = RESTORED if step.status == APPLIED else step.status
                step.detail = (step.detail + "; " if step.detail else "") + "rolled back ({})" \
                    .format(action)
                self._emit("restored", "Rolled back change {} ({})".format(step.index, action),
                           level="success", index=step.index)
            except NetRewindError as exc:
                errors.append("change {}: {}".format(step.index, exc))
                step.status = RESTORE_FAILED
                self._emit("restore_failed", "Could not roll back change {}: {}".format(
                    step.index, exc), level="error", index=step.index)

        if errors:
            report.outcome = ROLLBACK_FAILED
            report.rollback_detail = "manual action required - " + "; ".join(errors)
        else:
            report.outcome = ROLLED_BACK
            report.rollback_verified = True
            report.rollback_detail = "{} section(s) restored and verified against backup" \
                .format(len(touched))
            # Informational whole-config comparison.  Not fatal: on a busy device
            # unrelated, legitimate differences can appear while we work.
            try:
                full = self.client.get_config(filter_xml=NATIVE_FILTER)
                same = canonical(full) == canonical(report.backup.data)
                report.rollback_detail += ("; full running-config identical to backup" if same
                                           else "; note: other parts of the config differ from "
                                           "the backup (not touched by this run)")
            except NetRewindError:
                pass
        self._emit("rollback_done", report.rollback_detail,
                   level="error" if errors else "warning")

    # -- helpers ---------------------------------------------------------------
    @staticmethod
    def _anything_applied(report: RunReport) -> bool:
        return any(s.status not in (NOT_RUN, REJECTED) for s in report.steps)

    def _record(self, report: RunReport) -> None:
        if self.notifier is not None:
            try:
                from netrewind.webex import format_run_message
                self.notifier.send_markdown(format_run_message(report.to_dict()))
                report.notified = True
                self._emit("notified", "Posted result to Webex Teams", level="success")
            except WebexError as exc:
                self._emit("notify_failed", "Webex notification failed: {} (kept in local "
                           "history)".format(exc), level="warning")
        if self.history is not None:
            path = self.history.record(report.to_dict())
            self._emit("history", "Report saved to {}".format(path), path=str(path))

    def _emit(self, stage: str, message: str, level: str = "info", **data: Any) -> None:
        getattr(log, "error" if level == "error" else "warning" if level == "warning"
                else "info")("[%s] %s", stage, message)
        if self.on_event:
            data["level"] = level
            self.on_event(stage, message, data)
