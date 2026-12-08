ARG NGINX_IMAGE=docker.m.daocloud.io/library/nginx:1.27-alpine
FROM ${NGINX_IMAGE}
COPY apps/after-sales/retired/nginx.conf /etc/nginx/conf.d/default.conf
COPY apps/after-sales/retired/index.html /usr/share/nginx/html/index.html
COPY apps/after-sales/retired/legacy-guide.js /usr/share/nginx/html/legacy-guide.js
HEALTHCHECK --interval=5s --timeout=2s CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
