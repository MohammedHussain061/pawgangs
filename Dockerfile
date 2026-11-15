FROM python:3.12-slim

# Install dependencies and setup non-root user
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser
WORKDIR /app
RUN chown -R appuser:appuser /app

COPY --chown=appuser:appuser pyproject.toml .
COPY --chown=appuser:appuser app ./app
RUN pip install --no-cache-dir .[dev]

COPY --chown=appuser:appuser . .

USER appuser
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
