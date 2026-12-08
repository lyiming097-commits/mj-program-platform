ARG PLAYWRIGHT_IMAGE=mcr.microsoft.com/playwright:v1.55.0-noble
ARG PYTHON_IMAGE=docker.m.daocloud.io/library/python:3.11-slim
FROM ${PLAYWRIGHT_IMAGE} AS lecai_browser

FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
WORKDIR /app

ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PIP_TRUSTED_HOST=mirrors.aliyun.com
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
ENV PIP_TRUSTED_HOST=${PIP_TRUSTED_HOST}
ENV LECAI_CHROMIUM_BINARY=/opt/lecai-chromium/chrome

COPY apps/procurement-intelligence/backend/requirements.txt /tmp/requirements.txt
RUN apt-get update \
    && apt-get install -y --no-install-recommends antiword chromium libarchive-tools \
    && rm -f /usr/lib/chromium/chromium \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --upgrade pip && python -m pip install -r /tmp/requirements.txt
COPY --from=lecai_browser /ms-playwright/chromium-1187/chrome-linux /opt/lecai-chromium
COPY apps/procurement-intelligence/backend /app
COPY packages/platform-backend/platform_auth /app/platform_auth
COPY docker/backend/sitecustomize.py /app/sitecustomize.py
COPY docker/backend/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /app/staticfiles

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
CMD ["gunicorn", "mj_backend.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
