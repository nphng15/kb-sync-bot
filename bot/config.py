"""Runtime settings, read from environment variables (and .env if present)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # optional in production images
    load_dotenv = None


MAX_CHUNK_TOKENS = 512  # Gemini File Search white_space_config limit


@dataclass(frozen=True)
class Settings:
    api_key: str
    store_name: str | None         # "fileSearchStores/..."; if unset, found/created by display name
    store_display_name: str
    article_limit: int | None      # None = every published article
    chunk_size: int                # max tokens per chunk
    chunk_overlap: int             # tokens shared by neighbouring chunks
    articles_dir: Path
    report_path: Path
    model: str


def _int_or_none(value: str | None) -> int | None:
    return int(value) if value not in (None, "", "0") else None


def load_settings() -> Settings:
    if load_dotenv:
        load_dotenv()
    # The brief runs `docker run -e API_KEY=...`; also accept the SDK's usual names.
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or os.getenv("API_KEY")
    if not api_key:
        raise SystemExit("Missing API key: set GEMINI_API_KEY (or API_KEY).")
    chunk_size = int(os.getenv("CHUNK_SIZE_TOKENS", "512"))
    chunk_overlap = int(os.getenv("CHUNK_OVERLAP_TOKENS", "128"))
    # Gemini rejects chunks above 512 tokens; fail before uploading anything.
    if not 0 < chunk_size <= MAX_CHUNK_TOKENS or not 0 <= chunk_overlap < chunk_size:
        raise SystemExit(f"Invalid chunking: need 0 < CHUNK_SIZE_TOKENS <= {MAX_CHUNK_TOKENS} "
                         "and 0 <= CHUNK_OVERLAP_TOKENS < CHUNK_SIZE_TOKENS.")
    return Settings(
        api_key=api_key,
        store_name=os.getenv("FILE_SEARCH_STORE_NAME") or None,
        store_display_name=os.getenv("STORE_DISPLAY_NAME", "optibot-kb"),
        article_limit=_int_or_none(os.getenv("ARTICLE_LIMIT")),
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        articles_dir=Path(os.getenv("ARTICLES_DIR", "articles")),
        report_path=Path(os.getenv("RUN_REPORT_PATH", "last_run.json")),
        model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
    )
