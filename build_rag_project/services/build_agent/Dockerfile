# RAG Studio Build Agent（OpenCode sidecar）
# 构建上下文：rag-studio/
FROM node:22-bookworm-slim AS build

WORKDIR /app/services/build_agent
COPY services/build_agent/package.json services/build_agent/package-lock.json ./
RUN npm ci
COPY services/build_agent/tsconfig.json ./
COPY services/build_agent/src ./src
RUN npm run build

FROM node:22-bookworm-slim AS runtime

LABEL com.rag-studio.stack="rag" \
      com.rag-studio.component="build-agent" \
      com.rag-studio.managed-by="compose"

ENV PYTHONUNBUFFERED=1 \
    NODE_ENV=production \
    BUILD_AGENT_HOST=0.0.0.0 \
    BUILD_AGENT_PORT=7202 \
    BUILD_ASSETS=/app/build-assets \
    RAGCTL_BIN=/app/scripts/ragctl \
    BUILD_WORKSPACE_ROOT=/app/data/build-workspaces \
    PATH="/root/.opencode/bin:/root/.local/bin:$PATH"

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl git ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL https://opencode.ai/install | bash \
    && mkdir -p /app/data/build-workspaces /root/.local/share/opencode /root/.config/opencode

WORKDIR /app
COPY --from=build /app/services/build_agent/dist ./services/build_agent/dist
COPY services/build_agent/package.json services/build_agent/package-lock.json ./services/build_agent/
RUN cd services/build_agent && npm ci --omit=dev

COPY build-assets ./build-assets
COPY offline/skills ./offline/skills
COPY scripts/ragctl ./scripts/ragctl
RUN chmod +x scripts/ragctl

EXPOSE 7202

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
    CMD curl -fsS http://127.0.0.1:7202/health || exit 1

CMD ["node", "services/build_agent/dist/index.js"]
