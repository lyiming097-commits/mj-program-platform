ARG PYTHON_IMAGE=docker.m.daocloud.io/library/python:3.11-slim
FROM ${PYTHON_IMAGE} AS ofd-build
ARG APT_MIRROR=mirrors.aliyun.com
RUN sed -i "s|http://deb.debian.org|https://${APT_MIRROR}|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends default-jdk-headless maven \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY apps/maijie-expense/backend/ofd-renderer /build
RUN mvn --batch-mode --no-transfer-progress -DskipTests package

FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
WORKDIR /app

ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PIP_TRUSTED_HOST=mirrors.aliyun.com
ARG APT_MIRROR=mirrors.aliyun.com
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
ENV PIP_TRUSTED_HOST=${PIP_TRUSTED_HOST}

RUN set -eux; \
    if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
      sed -i \
        -e "s|http://deb.debian.org/debian|https://${APT_MIRROR}/debian|g" \
        -e "s|http://deb.debian.org/debian-security|https://${APT_MIRROR}/debian-security|g" \
        -e "s|http://security.debian.org/debian-security|https://${APT_MIRROR}/debian-security|g" \
        /etc/apt/sources.list.d/debian.sources; \
    fi; \
    apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng default-jre-headless fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

COPY apps/maijie-expense/backend/requirements.txt /tmp/requirements.txt
RUN python -m pip install --upgrade pip && python -m pip install -r /tmp/requirements.txt
COPY apps/maijie-expense/backend /app
COPY --from=ofd-build /build/target/ofd-renderer.jar /app/ofd-renderer.jar
COPY packages/platform-backend/platform_auth /app/platform_auth
COPY docker/backend/sitecustomize.py /app/sitecustomize.py
COPY docker/backend/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /app/staticfiles

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
CMD ["gunicorn", "mj_backend.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
