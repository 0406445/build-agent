FROM node:22-alpine AS build
WORKDIR /workspace
COPY apps/web/package.json apps/web/package-lock.json ./apps/web/
RUN cd apps/web && npm ci
COPY apps/web ./apps/web
COPY packages/shared ./packages/shared
ARG VITE_API_BASE_URL=http://localhost:8010/api
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN cd apps/web && npm run build

FROM nginx:1.27-alpine
COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /workspace/apps/web/dist /usr/share/nginx/html
EXPOSE 80
