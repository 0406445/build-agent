# RAG Studio API（FastAPI + 进程内 worker）
# 构建上下文：项目根目录（build_rag_project/）
FROM python:3.12-slim AS runtime

LABEL com.rag-studio.stack="rag" \
      com.rag-studio.component="api" \
      com.rag-studio.managed-by="compose"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# opencv-python（rapidocr 依赖）需要 libgl1 / libglib2.0-0；onnxruntime 需要 libgomp1
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 \
        libglib2.0-0 \
        libgomp1 \
        curl \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "uv==0.8.3"

WORKDIR /app

# 先装依赖，代码变动时可复用缓存层
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --no-dev --frozen --no-install-project

COPY apps/api/app ./app
COPY apps/api/alembic ./alembic
COPY apps/api/alembic.ini ./alembic.ini

RUN uv sync --no-dev --frozen \
    && mkdir -p /app/data/uploads \
    && useradd --create-home --uid 10001 rag \
    && chown -R rag:rag /app

USER rag
WORKDIR /app

EXPOSE 7201

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -fsS http://127.0.0.1:7201/health || exit 1

# worker 在 API 进程内启动，无需独立 worker 服务
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7201"]
