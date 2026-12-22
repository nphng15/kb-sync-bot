# KB Sync Bot

Scrapes the public help center (Zendesk API), turns each article into clean Markdown, and keeps a
**Gemini File Search store** in sync so a support assistant can answer with cited article URLs.
`main.py` runs once and exits; a daily scheduled job re-scrapes and uploads only what changed.

## Setup

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.sample .env        # set GEMINI_API_KEY (API_KEY also works)
```

## Run locally

```bash
.venv/bin/python main.py                                    # scrape + sync, prints a JSON run report
.venv/bin/python -m bot.export --out articles --limit 30    # scrape to Markdown only, no upload
.venv/bin/python scripts/ask.py "How do I add a YouTube video?"
.venv/bin/python -m pytest                                  # 30 tests, no network needed
```

## Docker

```bash
docker build -t kb-sync .
docker run --rm -e API_KEY=... kb-sync      # runs once, exits 0 on success
```

## How it works

1. **Scrape** – `GET /api/v2/help_center/en-us/articles.json` (100 per page, retry/backoff). The API
   returns only the article body, so site nav/footer never enters the pipeline. 399 articles today.
2. **Clean** – BeautifulSoup + markdownify: drop styles/scripts/`data-*`, ATX headings, fenced code
   blocks, relative and `#anchor` links rewritten to absolute URLs, "NOTE/TIP" one-cell tables turned
   into blockquotes, real tables get a proper header row, video embeds become links. Each file starts
   with `# Title` and an `Article URL:` line. Saved as `articles/<id>-<slug>.md`.
3. **Delta** – every uploaded document carries `custom_metadata`: `article_id`, SHA-256
   `content_hash`, `url`, `format_version`. Each run lists the store and compares:
   new id → **added**; hash differs → **updated** (new copy indexed first, old one deleted after);
   same hash → **skipped**; gone from the help center → **deleted** (full runs only). The state lives
   in the store itself, so the job needs no database or volume.
4. **Upload** – `upload_to_file_search_store`, 4 in parallel, each polled until indexed. A failed
   upload never removes the previous version; the run exits 1 so the scheduler flags it.

**Chunking:** whitespace chunking, **512 tokens max (Gemini's limit), 128 overlap**. Articles are
short (median ≈ 1.4k tokens), so ~512-token chunks match one section of a how-to; 25 % overlap keeps a
step that straddles a boundary intact. The document `display_name` is the article URL, so every chunk
(not only the first) is cited with its URL. Gemini does not report chunk counts, so the log shows an
estimate computed locally with the same window rule: **399 files, ≈ 1,886 chunks**.

## Daily job (GitHub Actions)

[`daily-sync.yml`](.github/workflows/daily-sync.yml) builds the `Dockerfile` and runs the container
**every day at 02:17 UTC** (or on demand via *Run workflow*). Repo secrets: `GEMINI_API_KEY` and
`GIST_TOKEN` (`gist` scope only). Actions logs in a private repo need repo access, so each run also
writes `last_run.log` + `last_run.json` to a gist anyone with the link can open.

**Job logs:** https://gist.github.com/nphng15/19a547b6eeb0a12a6b8774838a7a630c
(latest run; [revisions](https://gist.github.com/nphng15/19a547b6eeb0a12a6b8774838a7a630c/revisions) = past runs)

Each run prints one JSON line, e.g.
`{"added": 0, "updated": 2, "skipped": 397, "deleted": 0, "failed": 0, "files_embedded": 2, ...}`

## Sample answer

Output of `scripts/ask.py`: Gemini with the verbatim system prompt and the synced store. It is used
instead of the AI Studio chat because Google documents File Search stores as an API-only tool.

![Assistant answering with citations](docs/screenshot.png)
