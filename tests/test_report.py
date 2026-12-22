import json
import logging
from types import SimpleNamespace as NS

import requests

from bot.report import LogCapture, publish_to_gist


class FakeSession:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def patch(self, url, json, headers, timeout):
        self.calls.append(NS(url=url, json=json, headers=headers))
        if self.fail:
            raise requests.ConnectionError("down")
        return NS(raise_for_status=lambda: None, json=lambda: {"html_url": "https://gist/x"})


def test_skipped_when_not_configured(monkeypatch):
    monkeypatch.delenv("GIST_ID", raising=False)
    monkeypatch.delenv("GIST_TOKEN", raising=False)
    session = FakeSession()
    assert publish_to_gist({"added": 1}, "log", 0, session) is False
    assert session.calls == []


def test_publishes_report_and_log(monkeypatch):
    monkeypatch.setenv("GIST_ID", "abc")
    monkeypatch.setenv("GIST_TOKEN", "t")
    session = FakeSession()
    assert publish_to_gist({"added": 2, "skipped": 397}, "line1\n", 0, session) is True
    call = session.calls[0]
    assert call.url == "https://api.github.com/gists/abc"
    assert call.headers["Authorization"] == "Bearer t"
    files = call.json["files"]
    assert json.loads(files["last_run.json"]["content"]) == {"exit_code": 0, "added": 2, "skipped": 397}
    assert files["last_run.log"]["content"] == "line1\n"


def test_failure_to_publish_does_not_raise(monkeypatch):
    monkeypatch.setenv("GIST_ID", "abc")
    monkeypatch.setenv("GIST_TOKEN", "t")
    assert publish_to_gist(None, "", 1, FakeSession(fail=True)) is False


def test_log_capture_keeps_formatted_lines():
    capture = LogCapture(logging.Formatter("%(levelname)s %(message)s"))
    logger = logging.getLogger("capture-test")
    logger.addHandler(capture)
    logger.setLevel(logging.INFO)
    logger.info("hello")
    assert capture.text == "INFO hello\n"
