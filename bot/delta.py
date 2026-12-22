"""Decide which articles to add, replace, keep or delete. Pure logic, no I/O."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class LocalDoc:
    """An article as scraped this run."""
    article_id: str
    filename: str
    content: str
    updated_at: str = ""
    url: str = ""          # public article URL; used as the citation title

    @property
    def content_hash(self) -> str:
        return content_hash(self.content)


@dataclass(frozen=True)
class RemoteDoc:
    """A document already in the store, identified by its custom metadata."""
    article_id: str
    remote_id: str   # vector store document name
    content_hash: str


@dataclass
class Delta:
    added: list[LocalDoc] = field(default_factory=list)
    # (new version, old remote document to delete once the new one is indexed)
    updated: list[tuple[LocalDoc, RemoteDoc]] = field(default_factory=list)
    skipped: list[LocalDoc] = field(default_factory=list)
    # Remote documents to delete outright: articles gone from the help center,
    # or duplicate copies left behind by an interrupted run.
    removed: list[RemoteDoc] = field(default_factory=list)

    @property
    def to_upload(self) -> list[LocalDoc]:
        return self.added + [new for new, _ in self.updated]


def plan_delta(local: list[LocalDoc], remote: list[RemoteDoc], prune: bool) -> Delta:
    """Compare scraped docs with the vector store.

    `prune` deletes remote articles missing from `local`. Only enable it for a
    full scrape: with ARTICLE_LIMIT set, "missing" just means "not fetched".
    """
    by_id: dict[str, list[RemoteDoc]] = defaultdict(list)
    for r in remote:
        by_id[r.article_id].append(r)

    delta = Delta()
    seen: set[str] = set()
    for doc in local:
        seen.add(doc.article_id)
        copies = by_id.get(doc.article_id, [])
        if not copies:
            delta.added.append(doc)
            continue
        match = next((c for c in copies if c.content_hash == doc.content_hash), None)
        if match:
            delta.skipped.append(doc)
            delta.removed.extend(c for c in copies if c is not match)
        else:
            delta.updated.append((doc, copies[0]))
            delta.removed.extend(copies[1:])

    if prune:
        for article_id, copies in by_id.items():
            if article_id not in seen:
                delta.removed.extend(copies)
    return delta
