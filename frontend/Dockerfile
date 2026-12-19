FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:stable-alpine
RUN apk add --no-cache jq
COPY --from=build /app/dist/ /usr/share/nginx/html/
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docker-entrypoint-runtime.sh /docker-entrypoint.d/40-portal-config.sh
RUN chmod 755 /docker-entrypoint.d/40-portal-config.sh
EXPOSE 80
