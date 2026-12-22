"""Scrape the help center, upload only new/changed articles, exit.

Runs once and exits 0 on success (non-zero on failure), so it can be used
both for the first load and as the daily scheduled job.
"""

from __future__ import annotations

import json
import logging
import sys

from google import genai

from bot.config import load_settings
from bot.export import export
from bot.report import LogCapture, publish_to_gist
from bot.sync import sync
from bot.uploader import FileSearchStore

log = logging.getLogger("main")


def run() -> tuple[dict | None, int]:
    settings = load_settings()
    client = genai.Client(api_key=settings.api_key)

    docs = export(settings.articles_dir, settings.article_limit)
    if not docs:
        log.error("Scrape returned no articles; refusing to touch the store")
        return None, 1

    store = FileSearchStore.ensure(client, settings.store_name, settings.store_display_name)
    report = sync(
        docs, store, settings.chunk_size, settings.chunk_overlap,
        prune=settings.article_limit is None,  # only a full scrape may delete
    )

    settings.report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)  # one JSON line, easy to find in platform logs
    return report, 1 if report["failed"] else 0


def setup_logging() -> LogCapture:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    capture = LogCapture(fmt)
    logging.basicConfig(level=logging.INFO, handlers=[console, capture])
    for noisy in ("httpx", "httpx2", "google_genai", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    return capture


def main() -> None:
    capture = setup_logging()
    report, code = None, 1
    try:
        report, code = run()
    except SystemExit as exc:          # config errors raised by load_settings
        log.error("%s", exc)
    except Exception:
        log.exception("Run failed")
    publish_to_gist(report, capture.text, code)
    sys.exit(code)


if __name__ == "__main__":
    main()
