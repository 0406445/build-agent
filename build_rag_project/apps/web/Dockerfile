# RAG Studio Web（Vite + React → nginx）
# 构建上下文：项目根目录（build_rag_project/），需要 packages/shared
FROM node:22-alpine AS build

WORKDIR /repo

COPY apps/web/package.json apps/web/package-lock.json ./apps/web/
RUN cd apps/web && npm ci

COPY packages/shared ./packages/shared
COPY apps/web ./apps/web

ARG VITE_API_BASE_URL=http://localhost:7201/api
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

RUN cd apps/web && npm run build

FROM nginx:1.27-alpine AS runtime

LABEL com.rag-studio.stack="rag" \
      com.rag-studio.component="web" \
      com.rag-studio.managed-by="compose"

COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /repo/apps/web/dist /usr/share/nginx/html

EXPOSE 80
