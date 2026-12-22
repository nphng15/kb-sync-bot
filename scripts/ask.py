"""Ask OptiBot a question with Gemini + File Search.

    python scripts/ask.py "How do I add a YouTube video?"
"""

from __future__ import annotations

import sys
from pathlib import Path

from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bot.config import load_settings  # noqa: E402
from bot.uploader import FileSearchStore  # noqa: E402

SYSTEM_PROMPT = (ROOT / "prompts" / "system_prompt.txt").read_text()


def main() -> None:
    question = " ".join(sys.argv[1:]) or "How do I add a YouTube video?"
    settings = load_settings()
    client = genai.Client(api_key=settings.api_key)
    store = FileSearchStore.ensure(client, settings.store_name, settings.store_display_name)

    resp = client.models.generate_content(
        model=settings.model,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=[types.Tool(file_search=types.FileSearch(file_search_store_names=[store.id]))],
        ),
    )
    print(f"Q: {question}\n")
    print(resp.text)

    meta = resp.candidates[0].grounding_metadata if resp.candidates else None
    titles = sorted({
        c.retrieved_context.title
        for c in (getattr(meta, "grounding_chunks", None) or [])
        if c.retrieved_context and c.retrieved_context.title
    })
    if titles:
        print("\nRetrieved from:", ", ".join(titles))


if __name__ == "__main__":
    main()
