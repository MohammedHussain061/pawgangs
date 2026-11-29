FROM python:3.12-slim

# Install dependencies and setup non-root user
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser
WORKDIR /app
RUN chown -R appuser:appuser /app

# Copy dependency manifest and package root first for layer caching
COPY --chown=appuser:appuser pyproject.toml .
COPY --chown=appuser:appuser app ./app
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir .

# Copy remaining application files, migrations, and configs (guarded by .dockerignore)
COPY --chown=appuser:appuser . .

USER appuser
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
