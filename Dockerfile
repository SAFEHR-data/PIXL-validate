FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    SETUPTOOLS_SCM_PRETEND_VERSION=0.0.0

WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE.md ./
COPY src ./src
COPY app.py manage.py ./
COPY pages ./pages
COPY examples ./examples
RUN uv sync --locked --no-dev

# Populate the "Included examples" source.
RUN uv run --no-sync python -m examples.download_samples

# Collect Django static files for whitenoise. Settings need these variables to
# load; the values are placeholders and are never used at runtime.
RUN SECRET_KEY=collectstatic DATABASE_URL=postgres://unused@localhost/unused \
    uv run --no-sync python manage.py collectstatic --noinput

RUN useradd --create-home --uid 1000 pixl \
    && mkdir -p /var/lib/pixl/media /app/outputs \
    && chown -R pixl /var/lib/pixl /app
USER pixl

ENV PATH="/app/.venv/bin:$PATH" \
    REVIEW_DB=/var/lib/pixl/reviews.sqlite3 \
    MEDIA_ROOT=/var/lib/pixl/media

# 8501: Streamlit app (default command). 8000: Django (gunicorn, see compose.yaml).
EXPOSE 8501 8000
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.headless=true"]
