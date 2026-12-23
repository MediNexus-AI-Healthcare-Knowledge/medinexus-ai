FROM node:26-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.30-alpine-slim
# Security updates that are newer than the image. Use 0 where the package servers of Alpine and nginx can't be reached.
ARG SYSTEM_UPDATES=1
USER root
RUN if [ "$SYSTEM_UPDATES" = 1 ]; then apk upgrade --no-cache; fi
USER 101
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
