# ==============================================================================
# Multi-stage Dockerfile for FastAPI Backend Application
# ==============================================================================

# ------------------------------------------------------------------------------
# Stage 1: Builder
# ------------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS builder

# Install uv for fast, deterministic dependency compilation
COPY --from=ghcr.io/astral-sh/uv:0.5.26 /uv /bin/uv

WORKDIR /app

# Copy dependency definition files
COPY apps/api/pyproject.toml apps/api/uv.lock ./

# Install locked production dependencies into /app/.venv
RUN uv sync --no-install-project --no-dev

# ------------------------------------------------------------------------------
# Stage 2: Production Runner
# ------------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runner

# Security Invariant: Create unprivileged system group and user
RUN groupadd -g 10001 lims && \
    useradd -u 10001 -g lims -s /bin/sh -m -d /home/lims lims

# Install system dependencies for weasyprint (HTML/CSS to PDF)
# cairo, pango, gdk-pixbuf, libffi, and fonts for PDF rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    libcairo2 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libgdk-pixbuf-2.0-0 \
    libffi-dev \
    shared-mime-info \
    fonts-dejavu-core \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENVIRONMENT=production

# Copy compiled virtual environment from builder stage
COPY --from=builder --chown=lims:lims /app/.venv /app/.venv

# Copy application source code and migrations
COPY --chown=lims:lims apps/api/app /app/app
COPY --chown=lims:lims apps/api/migrations /app/migrations
COPY --chown=lims:lims apps/api/alembic.ini /app/alembic.ini
COPY --chown=lims:lims apps/api/pyproject.toml /app/pyproject.toml

# Switch to unprivileged non-root user
USER lims

EXPOSE 8000

# Container liveness healthcheck using Python standard library (no curl required)
HEALTHCHECK --interval=10s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live')"

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
