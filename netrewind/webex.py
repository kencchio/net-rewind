"""Webex Teams REST API client (``POST /v1/messages`` over HTTPS).

Design notes
* Authenticates with a **bot** access token (does not expire, posts as the bot).
* Retries on HTTP 429 (honouring ``Retry-After``) and on 5xx with exponential
  backoff; gives up quickly on 4xx errors that retrying cannot fix.
* A Webex outage must never stop a rollback: the engine catches
  :class:`WebexError` and keeps the incident in the local log instead.
"""

import logging
import time
from typing import Any, Callable, Dict, Optional

import requests

from netrewind.exceptions import WebexError

log = logging.getLogger(__name__)

WEBEX_API = "https://webexapis.com/v1"
#: Webex rejects message bodies over 7439 bytes.
MAX_MARKDOWN_BYTES = 7000

OUTCOME_HEADLINES = {
    "SUCCESS": "✅ **Change applied successfully**",
    "ROLLED_BACK": "⚠️ **INCIDENT: change failed - device rolled back to its original state**",
    "ROLLBACK_FAILED": "🚨 **CRITICAL: change failed and automatic rollback FAILED - "
                       "manual action required**",
    "ABORTED": "⛔ **Change aborted before touching the device**",
}


class WebexNotifier:
    def __init__(self, token: str, room_id: str, session: Optional[requests.Session] = None,
                 base_url: str = WEBEX_API, timeout: float = 10.0, max_retries: int = 3,
                 sleep: Callable[[float], None] = time.sleep):
        if not token or not room_id:
            raise WebexError("WEBEX_BOT_TOKEN and WEBEX_ROOM_ID must both be set")
        self.room_id = room_id
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self._sleep = sleep
        self.session = session or requests.Session()
        self.session.headers.update({"Authorization": "Bearer {}".format(token),
                                     "Content-Type": "application/json"})

    def _request(self, method: str, path: str, **kwargs) -> Dict[str, Any]:
        url = self.base_url + path
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = self.session.request(method, url, timeout=self.timeout, **kwargs)
            except requests.RequestException as exc:
                if attempt == self.max_retries:
                    raise WebexError("Cannot reach Webex API: {}".format(exc)) from exc
                self._sleep(2 ** attempt)
                continue
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == self.max_retries:
                    break
                wait = float(resp.headers.get("Retry-After", 2 ** attempt))
                log.warning("Webex returned %s, retrying in %.0fs", resp.status_code, wait)
                self._sleep(wait)
                continue
            if resp.status_code == 401:
                raise WebexError("Webex rejected the bot token (401). Check WEBEX_BOT_TOKEN.")
            if resp.status_code == 404:
                raise WebexError("Webex room not found (404). Check WEBEX_ROOM_ID and that the "
                                 "bot has been added to the room.")
            if resp.status_code >= 400:
                raise WebexError("Webex API error {}: {}".format(resp.status_code,
                                                                 resp.text[:200]))
            return resp.json() if resp.content else {}
        raise WebexError("Webex API still failing after {} attempts (HTTP {})"
                         .format(self.max_retries, resp.status_code))

    def send_markdown(self, markdown: str) -> Dict[str, Any]:
        """Post a markdown message to the configured room and return the API response."""
        body = markdown
        if len(body.encode("utf-8")) > MAX_MARKDOWN_BYTES:
            body = body.encode("utf-8")[:MAX_MARKDOWN_BYTES].decode("utf-8", "ignore")
            body += "\n\n_(truncated - see local change history for full details)_"
        result = self._request("POST", "/messages", json={"roomId": self.room_id,
                                                          "markdown": body})
        log.info("Posted Webex message %s", result.get("id"))
        return result

    def room_title(self) -> str:
        """Fetch the room (proves the token works and the bot is a member)."""
        return self._request("GET", "/rooms/{}".format(self.room_id)).get("title", "")


def format_run_message(report: Dict[str, Any]) -> str:
    """Render a change-run report (``RunReport.to_dict()``) as Webex markdown."""
    cr = report.get("change_request", {})
    device = report.get("device", {})
    lines = [
        OUTCOME_HEADLINES.get(report.get("outcome", ""), "**Change run finished**"),
        "",
        "**Change request:** {} - {}".format(cr.get("id", "?"), cr.get("title", "")),
        "**Device:** {} ({})".format(device.get("hostname") or "?", device.get("host", "?")),
        "**Run ID:** `{}`  |  **Operator:** {}".format(report.get("run_id", "?"),
                                                       report.get("operator", "?")),
    ]
    backup = report.get("backup") or {}
    if backup.get("file"):
        lines.append("**Pre-change backup:** `{}` (sha256 `{}`)".format(
            backup["file"], (backup.get("sha256") or "")[:12]))
    lines += ["", "**Changes:**"]
    for step in report.get("steps", []):
        detail = " - {}".format(step["detail"]) if step.get("detail") else ""
        lines.append("{}. `{}` {}{}".format(step["index"], step["status"], step["change"], detail))
    if report.get("checks"):
        lines += ["", "**Health checks:**"]
        for check in report["checks"]:
            lines.append("- `{}` {} - {}".format(check["status"], check["name"], check["detail"]))
    rollback = report.get("rollback") or {}
    if rollback.get("performed"):
        lines += ["", "**Rollback:** {} - {}".format(
            "verified ✅" if rollback.get("verified") else "NOT verified ❌",
            rollback.get("detail", ""))]
    if report.get("error"):
        lines += ["", "**Error:** {}".format(report["error"])]
    lines += ["", "_Duration {:.1f}s - logged by NetRewind ⏪_".format(
        report.get("duration_s", 0.0))]
    return "\n".join(lines)
