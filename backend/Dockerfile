FROM python:3.13-slim AS base
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock ./

FROM base AS test
RUN uv sync --locked
COPY . .
CMD ["sh", "-c", "ruff check --no-cache . && ruff format --no-cache --check . && pytest -p no:cacheprovider"]

FROM base AS app
RUN uv sync --locked --no-dev
COPY fraud_app ./fraud_app
RUN useradd --no-create-home app
USER app
EXPOSE 8000
HEALTHCHECK --interval=3s --timeout=3s --retries=20 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["uvicorn", "fraud_app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
