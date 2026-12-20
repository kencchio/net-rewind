"""Tests for scripts/ci_notify.py: the message text, the Webex request, and the rule
that notification trouble never fails a build.  No test touches the network.
"""

import io
import json
import socket
import urllib.error

import pytest

from scripts import ci_notify

SECRET = "SECRET-BOT-TOKEN"
CREDS = {"WEBEX_BOT_TOKEN": SECRET, "WEBEX_ROOM_ID": "room-123"}
BUILD_ENV = dict(CREDS, BRANCH_NAME="feature/x", BUILD_NUMBER="7",
                 BUILD_URL="http://jenkins.local/job/net-rewind/7/",
                 GIT_COMMIT="0123456789abcdef")


class FakeResponse:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


def recording_opener(status=200):
    """A stand-in for urlopen that records each request instead of sending it."""
    calls = []

    def opener(request, timeout=None):
        calls.append((request, timeout))
        return FakeResponse(status)

    opener.calls = calls
    return opener


def failing_opener(error):
    def opener(request, timeout=None):
        raise error
    return opener


# --- message text ------------------------------------------------------------

def test_message_contains_status_branch_build_commit_and_link():
    text = ci_notify.build_message("SUCCESS", BUILD_ENV)
    assert "SUCCESS" in text
    assert "feature/x" in text and "#7" in text
    assert "`0123456`" in text
    assert "http://jenkins.local/job/net-rewind/7/" in text


def test_each_status_gets_its_own_icon():
    icons = {ci_notify.build_message(s, {}).split(" ")[0]
             for s in ("SUCCESS", "UNSTABLE", "FAILURE", "ABORTED")}
    assert len(icons) == 4


def test_unknown_status_still_produces_a_message():
    assert "SURPRISE" in ci_notify.build_message("surprise", {})


def test_pull_request_title_and_author_are_included():
    env = dict(BUILD_ENV, CHANGE_TITLE="Add backups", CHANGE_AUTHOR="christian")
    text = ci_notify.build_message("FAILURE", env)
    assert "Add backups (christian)" in text


def test_message_works_with_almost_no_jenkins_variables():
    text = ci_notify.build_message("SUCCESS", {})
    assert "unknown branch" in text and "#?" in text


# --- the Webex request -------------------------------------------------------

def test_post_message_builds_the_expected_request():
    opener = recording_opener()
    status = ci_notify.post_message(SECRET, "room-123", "hello", opener)
    request, timeout = opener.calls[0]
    assert status == 200
    assert request.full_url == "https://webexapis.com/v1/messages"
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer " + SECRET
    assert request.get_header("Content-type") == "application/json"
    assert json.loads(request.data.decode("utf-8")) == {"roomId": "room-123", "markdown": "hello"}
    assert timeout == ci_notify.TIMEOUT_SECONDS


def test_main_sends_one_message_and_reports_success(capsys):
    opener = recording_opener()
    assert ci_notify.main(["SUCCESS"], BUILD_ENV, opener) == 0
    assert len(opener.calls) == 1
    out = capsys.readouterr().out
    assert "posted the SUCCESS result" in out
    assert SECRET not in out


def test_status_argument_is_case_insensitive():
    opener = recording_opener()
    ci_notify.main(["failure"], BUILD_ENV, opener)
    sent = json.loads(opener.calls[0][0].data.decode("utf-8"))
    assert "FAILURE" in sent["markdown"]


# --- trouble must never fail the build --------------------------------------

def test_missing_credentials_skip_quietly_and_send_nothing(capsys):
    opener = recording_opener()
    assert ci_notify.main(["SUCCESS"], {"BUILD_NUMBER": "1"}, opener) == 0
    assert opener.calls == []
    assert "skipping" in capsys.readouterr().out


def test_blank_credentials_count_as_missing():
    opener = recording_opener()
    assert ci_notify.main(["SUCCESS"], {"WEBEX_BOT_TOKEN": " ", "WEBEX_ROOM_ID": ""}, opener) == 0
    assert opener.calls == []


def test_webex_rejecting_the_token_does_not_fail_the_build(capsys):
    error = urllib.error.HTTPError(ci_notify.WEBEX_MESSAGES_URL, 401, "Unauthorized",
                                   {}, io.BytesIO(b""))
    assert ci_notify.main(["FAILURE"], BUILD_ENV, failing_opener(error)) == 0
    out = capsys.readouterr().out
    assert "HTTP 401" in out
    assert SECRET not in out


def test_webex_unreachable_does_not_fail_the_build(capsys):
    error = urllib.error.URLError("name resolution failed")
    assert ci_notify.main(["FAILURE"], BUILD_ENV, failing_opener(error)) == 0
    assert "could not reach Webex" in capsys.readouterr().out


def test_timeout_does_not_fail_the_build(capsys):
    assert ci_notify.main(["SUCCESS"], BUILD_ENV, failing_opener(socket.timeout())) == 0
    assert "could not reach Webex" in capsys.readouterr().out


# --- dry run and usage -------------------------------------------------------

def test_dry_run_prints_the_message_and_sends_nothing(capsys):
    opener = recording_opener()
    assert ci_notify.main(["SUCCESS", "--dry-run"], BUILD_ENV, opener) == 0
    assert opener.calls == []
    out = capsys.readouterr().out
    assert "NetRewind CI" in json.loads(out)["markdown"]
    assert SECRET not in out


def test_missing_status_argument_is_a_usage_error():
    with pytest.raises(SystemExit) as excinfo:
        ci_notify.main([], BUILD_ENV, recording_opener())
    assert excinfo.value.code == 2
