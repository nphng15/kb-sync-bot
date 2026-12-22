"""CLI: scrape articles and write them as Markdown files (no upload).

    python -m bot.export --out articles --limit 50
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .cleaner import render_article, slug_for
from .delta import LocalDoc
from .scraper import fetch_articles

log = logging.getLogger(__name__)


def export(out_dir: Path, limit: int | None = None) -> list[LocalDoc]:
    """Scrape and write `<slug>.md` files. Returns the docs written."""
    out_dir.mkdir(parents=True, exist_ok=True)
    docs: list[LocalDoc] = []
    for article in fetch_articles(limit=limit):
        doc = LocalDoc(
            article_id=str(article.id),
            filename=f"{slug_for(article)}.md",
            content=render_article(article),
            updated_at=article.updated_at,
            url=article.html_url,
        )
        (out_dir / doc.filename).write_text(doc.content, encoding="utf-8")
        docs.append(doc)
    log.info("Wrote %d Markdown files to %s", len(docs), out_dir)
    return docs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("articles"))
    parser.add_argument("--limit", type=int, default=None, help="max articles (default: all)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    export(args.out, args.limit)


if __name__ == "__main__":
    main()
