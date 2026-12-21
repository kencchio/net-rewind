"""Post a Jenkins build result to the "NetRewind - Change Incidents" Webex room.

Why this exists: the pipeline has to tell the team when a build breaks without
anyone watching Jenkins.  The script uses only the standard library, so it still
works when ``pip install`` is the step that failed, and it never fails the build
itself: a Webex outage must not turn a green build red.

Usage (from the Jenkinsfile)::

    python scripts/ci_notify.py SUCCESS
    python scripts/ci_notify.py FAILURE --dry-run    # show the message, send nothing

It reads WEBEX_BOT_TOKEN and WEBEX_ROOM_ID from the environment, plus the
variables Jenkins sets for every build (BRANCH_NAME, BUILD_NUMBER, BUILD_URL,
GIT_COMMIT, and CHANGE_TITLE / CHANGE_AUTHOR on pull-request builds).  The token
is never printed.
"""

import argparse
import http.client
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Callable, List, Mapping, Optional

WEBEX_MESSAGES_URL = "https://webexapis.com/v1/messages"
TIMEOUT_SECONDS = 10

# Unicode escapes keep this file ASCII-only.
ICONS = {
    "SUCCESS": "\u2705",
    "UNSTABLE": "\u26a0\ufe0f",
    "FAILURE": "\u274c",
    "ABORTED": "\u26d4",
}
DEFAULT_ICON = "\u2139\ufe0f"


def build_message(status: str, environ: Mapping[str, str]) -> str:
    """Return the Webex markdown text for one build result."""
    status = status.upper()
    branch = environ.get("BRANCH_NAME") or environ.get("GIT_BRANCH") or "unknown branch"
    lines = [
        "{} **NetRewind CI: {}**".format(ICONS.get(status, DEFAULT_ICON), status),
        "Branch `{}`, build #{}".format(branch, environ.get("BUILD_NUMBER", "?")),
    ]
    title = environ.get("CHANGE_TITLE")
    if title:
        author = environ.get("CHANGE_AUTHOR")
        lines.append("Pull request: {}{}".format(title, " ({})".format(author) if author else ""))
    commit = environ.get("GIT_COMMIT")
    if commit:
        lines.append("Commit `{}`".format(commit[:7]))
    url = environ.get("BUILD_URL")
    if url:
        lines.append("[Open the build]({})".format(url))
    return "\n\n".join(lines)


def post_message(token: str, room_id: str, markdown: str,
                 urlopen: Callable = urllib.request.urlopen) -> int:
    """Send one message to Webex and return the HTTP status code.

    ``urlopen`` is a parameter so tests can replace the network call.
    """
    body = json.dumps({"roomId": room_id, "markdown": markdown}).encode("utf-8")
    request = urllib.request.Request(
        WEBEX_MESSAGES_URL,
        data=body,
        method="POST",
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.status


def main(argv: Optional[List[str]] = None,
         environ: Optional[Mapping[str, str]] = None,
         urlopen: Callable = urllib.request.urlopen) -> int:
    parser = argparse.ArgumentParser(description="Post a Jenkins build result to Webex.")
    parser.add_argument("status", help="SUCCESS, UNSTABLE, FAILURE or ABORTED")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the message that would be sent and send nothing")
    args = parser.parse_args(argv)

    env = os.environ if environ is None else environ
    status = args.status.upper()
    message = build_message(status, env)

    if args.dry_run:
        # json.dumps escapes non-ASCII, so this prints safely on any console.
        print(json.dumps({"markdown": message}, indent=2))
        return 0

    token = env.get("WEBEX_BOT_TOKEN", "").strip()
    room_id = env.get("WEBEX_ROOM_ID", "").strip()
    if not token or not room_id:
        print("ci_notify: WEBEX_BOT_TOKEN or WEBEX_ROOM_ID is not set, skipping the Webex message")
        return 0

    try:
        code = post_message(token, room_id, message, urlopen)
    except urllib.error.HTTPError as exc:
        print("ci_notify: Webex answered HTTP {}, message not delivered".format(exc.code))
    except (urllib.error.URLError, http.client.HTTPException, OSError) as exc:
        print("ci_notify: could not reach Webex ({}), message not delivered".format(
            type(exc).__name__))
    else:
        print("ci_notify: posted the {} result to Webex (HTTP {})".format(status, code))
    return 0


if __name__ == "__main__":
    sys.exit(main())
