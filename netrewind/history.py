"""Local change history and logging.

Every run is appended to ``logs/change_history.jsonl`` (one JSON object per
line - easy to grep, diff and import) and a full report is written to
``logs/reports/<run_id>.json``.  This is the audit trail even when Webex is
unreachable.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List

HISTORY_FILE = "change_history.jsonl"
LOG_FILE = "netrewind.log"


class ChangeHistory:
    def __init__(self, log_dir: Path):
        self.log_dir = Path(log_dir)
        self.path = self.log_dir / HISTORY_FILE
        self.reports_dir = self.log_dir / "reports"

    def record(self, report: Dict[str, Any]) -> Path:
        """Append a summary line and write the full report; return the report path."""
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        report_path = self.reports_dir / "{}.json".format(report["run_id"])
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        summary = {key: report.get(key) for key in
                   ("run_id", "started_at", "outcome", "operator", "duration_s")}
        summary["change_request"] = (report.get("change_request") or {}).get("id")
        summary["host"] = (report.get("device") or {}).get("host")
        summary["report"] = str(report_path)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(summary) + "\n")
        return report_path

    def recent(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Return the newest ``limit`` summaries, newest first."""
        if not self.path.exists():
            return []
        entries = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # tolerate a half-written line
        return list(reversed(entries))[:limit]


def setup_logging(log_dir: Path, verbose: bool = False) -> None:
    """Log everything to ``logs/netrewind.log``; the console stays clean for Rich."""
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("netrewind")
    root.setLevel(logging.DEBUG)
    target = str((log_dir / LOG_FILE).resolve())
    for old in [h for h in root.handlers if isinstance(h, logging.FileHandler)]:
        if old.baseFilename != target:   # log dir changed: switch files
            root.removeHandler(old)
            old.close()
    if not any(isinstance(h, logging.FileHandler) for h in root.handlers):
        handler = logging.FileHandler(target, encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
        handler.setLevel(logging.DEBUG if verbose else logging.INFO)
        root.addHandler(handler)
    logging.getLogger("ncclient").setLevel(logging.WARNING)
