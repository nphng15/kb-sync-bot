"""Scrape -> diff -> upload delta. Used by main.py for both first load and daily runs."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from .chunks import chunks_for_text
from .delta import LocalDoc, plan_delta
from .uploader import FileSearchStore

log = logging.getLogger(__name__)


def sync(local: list[LocalDoc], store: FileSearchStore, chunk_size: int,
         chunk_overlap: int, prune: bool) -> dict:
    """Bring the store in line with `local`. Returns a run report."""
    started = datetime.now(timezone.utc)

    remote, unmanaged = store.list_docs()
    delta = plan_delta(local, remote, prune=prune)
    log.info("Plan: %d new, %d changed, %d unchanged, %d to delete (%d unmanaged docs ignored)",
             len(delta.added), len(delta.updated), len(delta.skipped), len(delta.removed), unmanaged)

    result = store.upload(delta.to_upload, chunk_size, chunk_overlap)
    ok = {d.article_id for d in result.succeeded}

    # Delete an old version only after its replacement is indexed, so the
    # assistant never loses an article mid-run.
    replaced = [old for new, old in delta.updated if new.article_id in ok]
    store.delete(replaced + delta.removed)

    added = [d for d in delta.added if d.article_id in ok]
    updated = [new for new, _ in delta.updated if new.article_id in ok]
    chunks = lambda docs: sum(chunks_for_text(d.content, chunk_size, chunk_overlap) for d in docs)  # noqa: E731
    chunks_embedded, chunks_total = chunks(added + updated), chunks(local)

    report = {
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "store": store.id,
        "articles_scraped": len(local),
        "added": len(added),
        "updated": len(updated),
        "skipped": len(delta.skipped),
        "deleted": len(delta.removed),
        "failed": len(result.failed),
        "files_embedded": len(added) + len(updated),
        "chunks_embedded_estimate": chunks_embedded,
        "chunks_in_store_estimate": chunks_total,
        "chunking": {"max_tokens_per_chunk": chunk_size, "max_overlap_tokens": chunk_overlap},
        "store_document_counts": store.file_counts(),
    }
    log.info("added=%d updated=%d skipped=%d deleted=%d failed=%d",
             report["added"], report["updated"], report["skipped"],
             report["deleted"], report["failed"])
    log.info("Embedded %d files (~%d chunks) this run; store holds %d articles (~%d chunks)",
             report["files_embedded"], chunks_embedded, len(local), chunks_total)
    return report
