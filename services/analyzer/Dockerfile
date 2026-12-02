# LogPilot AI Analyzer — FastAPI Microservice Dockerfile
FROM python:3.13-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Create non-root user for container security
RUN groupadd --system logpilot && useradd --system --gid logpilot --create-home logpilot

# Preserve monorepo relative depth (/workspace/services/analyzer) so workspace
# boundary discovery and sample project scanning resolve cleanly.
WORKDIR /workspace/services/analyzer

COPY services/analyzer/requirements.txt ./requirements.txt
RUN pip install --upgrade pip && pip install --no-cache-dir -r requirements.txt

COPY services/analyzer/app ./app
COPY services/analyzer/pytest.ini ./pytest.ini
COPY examples /workspace/examples

RUN chown -R logpilot:logpilot /workspace

USER logpilot

ENV HOST=0.0.0.0 \
    PORT=8000 \
    ENVIRONMENT=production \
    DEBUG=false \
    ALLOWED_BASE_DIR=/workspace

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
