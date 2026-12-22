"""Publish each run's log and report to a GitHub Gist.

Hosting platforms keep job logs private. Updating one public gist per run
gives a stable link to the latest run, and the gist's revision history
doubles as a log of past runs. Optional: does nothing unless GIST_ID and
GIST_TOKEN (a token with only the `gist` scope) are set.
"""

from __future__ import annotations

import json
import logging
import os

import requests

log = logging.getLogger(__name__)


class LogCapture(logging.Handler):
    """Keeps a copy of every formatted log line for publishing."""

    def __init__(self, fmt: logging.Formatter):
        super().__init__(level=logging.INFO)
        self.setFormatter(fmt)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))

    @property
    def text(self) -> str:
        return "\n".join(self.lines) + "\n"


def publish_to_gist(report: dict | None, log_text: str, exit_code: int,
                    session: requests.Session | None = None) -> bool:
    gist_id, token = os.getenv("GIST_ID"), os.getenv("GIST_TOKEN")
    if not (gist_id and token):
        return False
    payload = {"files": {
        "last_run.json": {"content": json.dumps(
            {"exit_code": exit_code, **(report or {})}, indent=2)},
        "last_run.log": {"content": log_text},
    }}
    try:
        resp = (session or requests).patch(
            f"https://api.github.com/gists/{gist_id}",
            json=payload,
            headers={"Authorization": f"Bearer {token}",
                     "Accept": "application/vnd.github+json"},
            timeout=30,
        )
        resp.raise_for_status()
        log.info("Published run log to %s", resp.json().get("html_url", gist_id))
        return True
    except requests.RequestException as exc:
        # Publishing is best effort: never turn a good sync into a failed run.
        log.warning("Could not publish run log to gist: %s", exc)
        return False
