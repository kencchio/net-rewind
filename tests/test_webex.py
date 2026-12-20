import pytest
import responses

from netrewind.exceptions import WebexError
from netrewind.webex import WEBEX_API, WebexNotifier, format_run_message

URL = WEBEX_API + "/messages"


def notifier(**kw):
    return WebexNotifier("tok", "room1", sleep=lambda s: None, **kw)


@responses.activate
def test_send_markdown_posts_to_room():
    responses.add(responses.POST, URL, json={"id": "msg1"})
    assert notifier().send_markdown("**hi**")["id"] == "msg1"
    req = responses.calls[0].request
    assert req.headers["Authorization"] == "Bearer tok"
    assert b'"markdown": "**hi**"' in req.body


@responses.activate
def test_retries_after_rate_limit():
    responses.add(responses.POST, URL, status=429, headers={"Retry-After": "1"})
    responses.add(responses.POST, URL, json={"id": "msg2"})
    waits = []
    n = WebexNotifier("tok", "room1", sleep=waits.append)
    assert n.send_markdown("x")["id"] == "msg2"
    assert waits == [1.0]


@responses.activate
def test_gives_up_after_repeated_server_errors():
    for _ in range(3):
        responses.add(responses.POST, URL, status=503)
    with pytest.raises(WebexError, match="3 attempts"):
        notifier().send_markdown("x")


@pytest.mark.parametrize("status, message", [(401, "bot token"), (404, "room not found"),
                                             (400, "API error 400")])
@responses.activate
def test_client_errors_are_not_retried(status, message):
    responses.add(responses.POST, URL, status=status, body="nope")
    with pytest.raises(WebexError, match=message):
        notifier().send_markdown("x")
    assert len(responses.calls) == 1


@responses.activate
def test_network_error_raises_webex_error():
    import requests
    responses.add(responses.POST, URL, body=requests.ConnectionError("down"))
    with pytest.raises(WebexError, match="Cannot reach"):
        notifier().send_markdown("x")


@responses.activate
def test_long_messages_are_truncated():
    responses.add(responses.POST, URL, json={"id": "m"})
    notifier().send_markdown("a" * 9000)
    assert len(responses.calls[0].request.body) < 7600


def test_requires_token_and_room():
    with pytest.raises(WebexError):
        WebexNotifier("", "room")


@responses.activate
def test_room_title():
    responses.add(responses.GET, WEBEX_API + "/rooms/room1", json={"title": "NetRewind - Change Incidents"})
    assert notifier().room_title() == "NetRewind - Change Incidents"


def test_incident_message_lists_steps_and_rollback():
    report = {
        "run_id": "R1", "outcome": "ROLLED_BACK", "operator": "ken", "duration_s": 3.2,
        "change_request": {"id": "CR-9", "title": "demo"},
        "device": {"host": "10.10.20.48", "hostname": "Cat8000V"},
        "backup": {"file": "b.xml", "sha256": "abcdef123456789"},
        "steps": [{"index": 1, "status": "RESTORED", "change": "Loopback100", "detail": ""},
                  {"index": 2, "status": "REJECTED", "change": "route", "detail": "refused"}],
        "checks": [{"name": "Loopback100 is up", "status": "PASS", "detail": "up"}],
        "rollback": {"performed": True, "verified": True, "detail": "2 restored"},
        "error": "change 2 rejected",
    }
    msg = format_run_message(report)
    assert "INCIDENT" in msg and "CR-9" in msg and "Cat8000V" in msg
    assert "`REJECTED` route - refused" in msg
    assert "verified ✅" in msg and "change 2 rejected" in msg


def test_success_message_has_no_rollback_section():
    msg = format_run_message({"outcome": "SUCCESS", "steps": [], "rollback": {}})
    assert "successfully" in msg and "Rollback" not in msg
