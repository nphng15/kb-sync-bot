"""Estimate how many chunks the File Search store will produce.

Gemini does not report chunk counts, so we model its whitespace chunking
locally: windows of `size` tokens that advance by `size - overlap` tokens.
Tokens are counted with tiktoken's cl100k_base, which is close to (not the
same as) Gemini's tokenizer, so the result is an estimate.
"""

from __future__ import annotations

import math
from functools import lru_cache


@lru_cache(maxsize=1)
def _encoder():
    try:
        import tiktoken
        return tiktoken.get_encoding("cl100k_base")  # offline approximation of Gemini tokens
    except Exception:  # offline or tiktoken missing: fall back to a heuristic
        return None


def count_tokens(text: str) -> int:
    enc = _encoder()
    if enc is None:
        return math.ceil(len(text) / 4)
    return len(enc.encode(text, disallowed_special=()))


def estimate_chunks(n_tokens: int, size: int, overlap: int) -> int:
    if overlap >= size:
        raise ValueError("overlap must be smaller than chunk size")
    if n_tokens <= 0:
        return 0
    if n_tokens <= size:
        return 1
    return 1 + math.ceil((n_tokens - size) / (size - overlap))


def chunks_for_text(text: str, size: int, overlap: int) -> int:
    return estimate_chunks(count_tokens(text), size, overlap)
