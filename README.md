# KB Sync Bot

Scrapes a public help center, converts it to clean Markdown and keeps a **Gemini File Search store** in
sync, so a support assistant can answer with cited article URLs.

## Live: https://optibot.ai.studio/

## Setup and run locally

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.sample .env                # set GEMINI_API_KEY
.venv/bin/python main.py           # scrape, upload the delta, print a JSON report
.venv/bin/python scripts/ask.py "How do I add a YouTube video?"
.venv/bin/python -m pytest         # no network needed

docker build -t kb-sync . && docker run --rm -e API_KEY=... kb-sync    # runs once, exits 0
```

## How it works

- **Scrape and clean:** the Zendesk API returns article bodies without nav or ads. Headings, code blocks,
  tables and images are kept; relative links become absolute so they still work when the bot quotes them.
  Output: `articles/<id>-<slug>.md`, each with an `Article URL:` line.
- **Delta:** each document stores its article id and a SHA-256 of its text as metadata. A run compares
  these with the fresh scrape and logs `added`, `updated`, `skipped` and `deleted`; no database needed.
  An old version is deleted only after its replacement is indexed.
- **Chunking:** up to 512 tokens (Gemini's maximum) with 128 overlap. That is about one section of a
  how-to, and the overlap keeps steps on a boundary intact. Every chunk carries the article URL as its
  title. 399 files, about 1,890 chunks (estimated locally, as Gemini does not report the count).

## Daily job

[GitHub Actions](.github/workflows/daily-sync.yml) runs the container every day at 07:00 Vietnam time (00:00 UTC).
**Logs:** [latest run](https://gist.github.com/nphng15/19a547b6eeb0a12a6b8774838a7a630c) ·
[past runs](https://gist.github.com/nphng15/19a547b6eeb0a12a6b8774838a7a630c/revisions)

## Sample answer

OptiBot as a Google AI Studio app (**Build**), using the synced store through the `fileSearch` tool; the
Playground chat itself has no File Search option. `scripts/ask.py` runs the same assistant locally.

<img src="docs/screenshot.png" alt="OptiBot in AI Studio answering with cited article URLs" width="700">
