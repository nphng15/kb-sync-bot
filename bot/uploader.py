"""Thin wrapper over the Gemini File Search Store API."""

from __future__ import annotations

import io
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from google import genai
from google.genai import errors

from .delta import LocalDoc, RemoteDoc

log = logging.getLogger(__name__)

UPLOAD_WORKERS = 4         # parallel uploads; keep low for free-tier rate limits
POLL_SECONDS = 2
MAX_WAIT_SECONDS = 600     # per document
PAGE_SIZE = 20             # max page size for documents.list

# Bump when the way documents are uploaded changes (display name, metadata,
# chunking...). Documents stored under another version are re-uploaded once,
# even if the article text itself did not change.
#   1: display_name = filename
#   2: display_name = article URL, so every chunk's citation title is the URL
FORMAT_VERSION = "2"


@dataclass
class UploadResult:
    succeeded: list[LocalDoc]
    failed: list[LocalDoc]


def _metadata(doc: LocalDoc) -> list[dict]:
    return [
        {"key": "article_id", "string_value": doc.article_id},
        {"key": "content_hash", "string_value": doc.content_hash},
        {"key": "filename", "string_value": doc.filename},
        {"key": "updated_at", "string_value": doc.updated_at},
        {"key": "url", "string_value": doc.url},
        {"key": "format_version", "string_value": FORMAT_VERSION},
    ]


def _state(doc) -> str:
    state = getattr(doc, "state", "")
    return getattr(state, "value", state) or ""


class FileSearchStore:
    def __init__(self, client: genai.Client, name: str):
        self.client = client
        self.id = name  # resource name, e.g. "fileSearchStores/abc123"

    @classmethod
    def ensure(cls, client: genai.Client, store_name: str | None,
               display_name: str) -> "FileSearchStore":
        """Use the given store, else reuse one with this display name, else create one."""
        if store_name:
            return cls(client, client.file_search_stores.get(name=store_name).name)
        for store in client.file_search_stores.list():
            if store.display_name == display_name:
                log.info("Using existing file search store %s (%s)", store.name, display_name)
                return cls(client, store.name)
        store = client.file_search_stores.create(config={"display_name": display_name})
        log.info("Created file search store %s (%s)", store.name, display_name)
        return cls(client, store.name)

    # ---- read ---------------------------------------------------------------

    def list_docs(self) -> tuple[list[RemoteDoc], int]:
        """Documents we manage (those with an article_id in custom_metadata).

        Documents that are not STATE_ACTIVE, or were uploaded under another
        FORMAT_VERSION, get an empty hash so they never count as up to date:
        the article is re-uploaded and the old copy deleted.
        Returns (docs, number of unmanaged documents left untouched).
        """
        docs, unmanaged = [], 0
        for d in self.client.file_search_stores.documents.list(
                parent=self.id, config={"page_size": PAGE_SIZE}):
            meta = {m.key: m.string_value for m in (d.custom_metadata or [])}
            if "article_id" not in meta:
                unmanaged += 1
                continue
            current = (_state(d) == "STATE_ACTIVE"
                       and meta.get("format_version") == FORMAT_VERSION)
            docs.append(RemoteDoc(
                article_id=meta["article_id"],
                remote_id=d.name,
                content_hash=meta.get("content_hash", "") if current else "",
            ))
        return docs, unmanaged

    def file_counts(self) -> dict:
        store = self.client.file_search_stores.get(name=self.id)
        return {
            "active": int(store.active_documents_count or 0),
            "pending": int(store.pending_documents_count or 0),
            "failed": int(store.failed_documents_count or 0),
        }

    # ---- write --------------------------------------------------------------

    def upload(self, docs: list[LocalDoc], chunk_size: int, chunk_overlap: int) -> UploadResult:
        """Upload and index docs; blocks until each one is indexed or fails."""
        if not docs:
            return UploadResult([], [])
        chunking = {"white_space_config": {
            "max_tokens_per_chunk": chunk_size,
            "max_overlap_tokens": chunk_overlap,
        }}
        with ThreadPoolExecutor(UPLOAD_WORKERS) as pool:
            ok = list(pool.map(lambda d: self._upload_one(d, chunking), docs))
        return UploadResult(
            succeeded=[d for d, good in zip(docs, ok) if good],
            failed=[d for d, good in zip(docs, ok) if not good],
        )

    def delete(self, docs: list[RemoteDoc]) -> None:
        for doc in docs:
            try:
                # force=True also deletes the document's chunks.
                self.client.file_search_stores.documents.delete(
                    name=doc.remote_id, config={"force": True})
            except errors.ClientError as exc:
                if getattr(exc, "code", None) != 404:
                    raise

    # ---- helpers ------------------------------------------------------------

    def _upload_one(self, doc: LocalDoc, chunking: dict) -> bool:
        op = None
        try:
            op = self.client.file_search_stores.upload_to_file_search_store(
                file_search_store_name=self.id,
                file=io.BytesIO(doc.content.encode("utf-8")),
                config={
                    # Returned as the citation title of every chunk, so the
                    # URL is available even for chunks deep inside an article.
                    "display_name": doc.url or doc.filename,
                    "mime_type": "text/plain",
                    "custom_metadata": _metadata(doc),
                    "chunking_config": chunking,
                },
            )
            deadline = time.monotonic() + MAX_WAIT_SECONDS
            while not op.done:
                if time.monotonic() > deadline:
                    raise TimeoutError("indexing did not finish in time")
                time.sleep(POLL_SECONDS)
                op = self.client.operations.get(op)
            if op.error:
                raise RuntimeError(op.error)
            return True
        except Exception as exc:  # one bad article must not stop the run
            log.error("Upload failed for %s: %s", doc.filename, exc)
            # A failed document may still exist in the store; remove it now.
            name = getattr(getattr(op, "response", None), "document_name", None)
            if name:
                self.delete([RemoteDoc(article_id=doc.article_id, remote_id=name, content_hash="")])
            return False
