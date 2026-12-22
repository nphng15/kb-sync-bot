"""Fetch Help Center articles from the public Zendesk API."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import requests

log = logging.getLogger(__name__)

BASE_URL = "https://support.optisigns.com"
ARTICLES_ENDPOINT = f"{BASE_URL}/api/v2/help_center/en-us/articles.json"
PAGE_SIZE = 100  # Zendesk maximum


@dataclass(frozen=True)
class Article:
    id: int
    title: str
    html_url: str
    body: str
    updated_at: str


def _get_json(session: requests.Session, url: str, params: dict | None = None,
              retries: int = 4) -> dict:
    """GET with simple exponential backoff; honours Retry-After on 429."""
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, params=params, timeout=30)
            if resp.status_code == 429 or resp.status_code >= 500:
                raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            if attempt == retries:
                raise
            retry_after = getattr(getattr(exc, "response", None), "headers", {}).get("Retry-After")
            delay = float(retry_after) if retry_after else 2 ** attempt
            log.warning("Request failed (%s); retrying in %.0fs", exc, delay)
            time.sleep(delay)
    raise AssertionError("unreachable")


def fetch_articles(limit: int | None = None,
                   session: requests.Session | None = None) -> list[Article]:
    """Return published articles, newest first by Zendesk's default order.

    `limit` caps the number returned (None = all).
    """
    session = session or requests.Session()
    session.headers.setdefault("User-Agent", "kb-sync-bot/1.0")

    articles: list[Article] = []
    url: str | None = ARTICLES_ENDPOINT
    params: dict | None = {"per_page": PAGE_SIZE}
    while url:
        data = _get_json(session, url, params)
        for raw in data.get("articles", []):
            if raw.get("draft") or not raw.get("body"):
                continue
            articles.append(Article(
                id=raw["id"],
                title=raw["title"].strip(),
                html_url=raw["html_url"],
                body=raw["body"],
                updated_at=raw["updated_at"],
            ))
            if limit is not None and len(articles) >= limit:
                return articles
        url, params = data.get("next_page"), None  # next_page already has the query
    log.info("Fetched %d articles", len(articles))
    return articles
