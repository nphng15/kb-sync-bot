# Runs the scrape -> delta upload job once, then exits.
#   docker build -t kb-sync .
#   docker run --rm -e API_KEY=... kb-sync
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TIKTOKEN_CACHE_DIR=/opt/tiktoken

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt \
 # Bake the tokenizer into the image so chunk estimates work without
 # downloading it on every daily run.
 && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')"

COPY bot/ bot/
COPY prompts/ prompts/
COPY scripts/ scripts/
COPY main.py .

# Run as an unprivileged user; it only needs to write articles/ and last_run.json.
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app

ENTRYPOINT ["python", "main.py"]
