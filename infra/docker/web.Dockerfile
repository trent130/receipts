# Dockerfile for the web app (spec 08, apps/web). Build context is the
# repository root:
#   docker build -f infra/docker/web.Dockerfile .
# apps/web is owned by lane web; this file only wires the container image.
FROM node:22-alpine AS build

WORKDIR /app

COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci

COPY apps/web/ ./
RUN npm run build

FROM nginx:1.27-alpine

COPY --from=build /app/dist /usr/share/nginx/html
COPY infra/docker/web.nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
