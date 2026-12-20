import json
import logging

from netrewind.history import ChangeHistory, setup_logging


def report(run_id, outcome="SUCCESS"):
    return {"run_id": run_id, "outcome": outcome, "started_at": "t", "operator": "ken",
            "duration_s": 1.0, "change_request": {"id": "CR-1"}, "device": {"host": "r1"}}


def test_record_writes_report_and_summary(tmp_path):
    history = ChangeHistory(tmp_path)
    path = history.record(report("R1", "ROLLED_BACK"))
    assert json.loads(path.read_text())["outcome"] == "ROLLED_BACK"
    line = json.loads(history.path.read_text().splitlines()[0])
    assert line["change_request"] == "CR-1" and line["host"] == "r1"


def test_recent_is_newest_first_and_limited(tmp_path):
    history = ChangeHistory(tmp_path)
    for i in range(5):
        history.record(report("R{}".format(i)))
    assert [e["run_id"] for e in history.recent(2)] == ["R4", "R3"]


def test_recent_tolerates_missing_file_and_bad_lines(tmp_path):
    history = ChangeHistory(tmp_path)
    assert history.recent() == []
    history.record(report("R1"))
    with history.path.open("a") as fh:
        fh.write("{not json\n")
    assert len(history.recent()) == 1


def test_setup_logging_writes_log_file(tmp_path):
    setup_logging(tmp_path)
    logging.getLogger("netrewind.test").info("hello log")
    for handler in logging.getLogger("netrewind").handlers:
        handler.flush()
    assert "hello log" in (tmp_path / "netrewind.log").read_text()
