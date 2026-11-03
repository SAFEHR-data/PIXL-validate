FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE.md ./
COPY src ./src
COPY app.py ./
COPY pages ./pages
COPY examples ./examples
RUN uv sync --locked --no-dev

# Populate the "Included examples" source.
RUN uv run --no-sync python -m examples.download_samples

RUN useradd --create-home --uid 1000 pixl \
    && mkdir -p /var/lib/pixl /app/outputs \
    && chown -R pixl /var/lib/pixl /app/outputs
USER pixl

ENV PATH="/app/.venv/bin:$PATH" \
    REVIEW_DB=/var/lib/pixl/reviews.sqlite3

EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.headless=true"]
