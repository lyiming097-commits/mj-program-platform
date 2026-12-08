from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from html import escape as html_escape
from pathlib import Path

from .app_registry import (
    APP_ID_RE,
    APP_NETWORK_POOL,
    APP_NETWORK_PREFIX_LENGTH,
    APP_NETWORK_RESERVED_SUBNETS,
    LoadedManifest,
    ManifestError,
    _require_int,
    _require_string,
    _network_ipv4_subnets,
    _validate_cross_manifest,
    _validate_manifest,
    discover_manifests,
    validate_runtime_model,
)


FRONTEND_DEPENDENCIES = {"@lucide/vue": "1.27.0", "vue": "3.5.13"}
FRONTEND_DEV_DEPENDENCIES = {
    "@tailwindcss/vite": "4.1.12",
    "@vitejs/plugin-vue": "5.2.4",
    "tailwindcss": "4.1.12",
    "vite": "^6.4.3",
}
FRONTEND_LOCK_TEMPLATE = Path(__file__).resolve().parent / "templates" / "frontend-package-lock.json"
STARTER_BLUEPRINT_DIR = Path(__file__).resolve().parents[1] / "apps" / "starter-app"
STARTER_BACKEND_BLUEPRINT_FILES = (
    "models.py",
    "org_client.py",
    "permissions.py",
    "tests.py",
    "urls.py",
    "views.py",
)
APP_NETWORK_FIRST_SUBNET_INDEX = 10
TASK_BASE_REF_PLACEHOLDER = "TASK_BASE_TAG_OR_COMMIT"


def _python_api_module(app_id: str) -> str:
    slug = app_id.replace("-", "_")
    prefix = "app_" if slug[0].isdigit() else ""
    return f"{prefix}{slug}_api"


def _postgres_identifier(app_id: str, suffix: str) -> str:
    slug = app_id.replace("-", "_")
    raw = f"{slug}_{suffix}"
    if len(raw) <= 63:
        return raw
    digest = hashlib.sha256(app_id.encode("ascii")).hexdigest()[:8]
    prefix_length = 63 - len(suffix) - len(digest) - 2
    return f"{slug[:prefix_length]}_{digest}_{suffix}"


def _allocate_app_networks(existing_manifests: list[LoadedManifest]):
    used_subnets = set(APP_NETWORK_RESERVED_SUBNETS)
    used_subnets.update({
        subnet
        for manifest in existing_manifests
        for network in manifest.data.get("compose", {}).get("networks", {}).values()
        if isinstance(network, dict)
        for subnet in _network_ipv4_subnets(network)
    })
    available_subnets = list(APP_NETWORK_POOL.subnets(new_prefix=APP_NETWORK_PREFIX_LENGTH))
    for index in range(APP_NETWORK_FIRST_SUBNET_INDEX, len(available_subnets) - 1, 2):
        edge_subnet = available_subnets[index]
        database_subnet = available_subnets[index + 1]
        if edge_subnet not in used_subnets and database_subnet not in used_subnets:
            return edge_subnet, database_subnet
    raise ManifestError(f"No free App network pair remains in {APP_NETWORK_POOL}")


def _network_definition(name: str, subnet, *, internal: bool = False) -> dict:
    definition = {
        "name": name,
        "ipam": {
            "driver": "default",
            "config": [{"subnet": str(subnet), "gateway": str(subnet.network_address + 1)}],
        },
    }
    if internal:
        definition["internal"] = True
    return definition


def _manifest(app_id: str, name: str, description: str, icon: str, order: int, *, edge_subnet, database_subnet) -> dict:
    slug = app_id.replace("-", "_")
    backend = f"{app_id}-backend"
    frontend = f"{app_id}-frontend"
    postgres = f"{app_id}-postgres"
    edge_network = f"{slug}_edge_net"
    database_network = f"{slug}_db_net"
    database_volume = f"{slug}_postgres_data"
    database_name = _postgres_identifier(app_id, "db")
    database_user = _postgres_identifier(app_id, "user")
    return {
        "schemaVersion": 1,
        "id": app_id,
        "name": name,
        "description": description,
        "icon": icon,
        "status": "active",
        "order": order,
        "portal": {"visible": True, "path": f"/{app_id}/"},
        "auth": {"internalService": {"name": backend, "service": backend}},
        "gatewayNetworks": [edge_network],
        "routes": [
            {"path": f"/api/{app_id}/", "target": backend, "port": 8000},
            {"path": f"/{app_id}", "exact": True, "target": frontend},
            {"path": f"/{app_id}/", "target": frontend},
        ],
        "secrets": [
            {
                "id": "django-secret",
                "file": "django.secret",
                "generateBytes": 48,
                "mounts": [{"service": backend, "env": "DJANGO_SECRET_KEY"}],
            },
            {
                "id": "database-password",
                "file": "database-password.secret",
                "generateBytes": 32,
                "mounts": [
                    {"service": backend, "env": "DB_PASSWORD"},
                    {"service": postgres, "env": "POSTGRES_PASSWORD"},
                ],
            },
        ],
        "compose": {
            "services": {
                backend: {
                    "x-platform-template": "backend",
                    "image": f"mj_program/{backend}:${{APP_VERSION:-local}}",
                    "container_name": f"mj_{slug}_backend",
                    "depends_on": {
                        postgres: {"condition": "service_healthy"},
                        "redis": {"condition": "service_started"},
                    },
                    "networks": [edge_network, "mj_services", database_network],
                    "build": {
                        "context": ".",
                        "dockerfile": f"apps/{app_id}/backend/Dockerfile",
                        "args": {
                            "PYTHON_IMAGE": "${PYTHON_IMAGE:-docker.m.daocloud.io/library/python:3.11-slim}",
                            "PIP_INDEX_URL": "${PIP_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}",
                            "PIP_TRUSTED_HOST": "${PIP_TRUSTED_HOST:-mirrors.aliyun.com}",
                        },
                    },
                    "environment": {
                        "DB_HOST": postgres,
                        "DB_NAME": database_name,
                        "DB_USER": database_user,
                        "RUN_MIGRATIONS": "1",
                        "RUN_SYNCDB": "0",
                        "COLLECT_STATIC": "0",
                    },
                    "healthcheck": {
                        "test": (
                            'python -c "import urllib.request; '
                            "urllib.request.urlopen('http://127.0.0.1:8000/api/health/ready', timeout=3).read()\""
                        ),
                    },
                },
                frontend: {
                    "x-platform-template": "frontend",
                    "image": f"mj_program/{frontend}:${{APP_VERSION:-local}}",
                    "container_name": f"mj_{slug}_frontend",
                    "networks": [edge_network],
                    "build": {
                        "context": ".",
                        "dockerfile": f"apps/{app_id}/frontend/Dockerfile",
                        "args": {
                            "NODE_IMAGE": "${NODE_IMAGE:-docker.m.daocloud.io/library/node:22-alpine}",
                            "NGINX_IMAGE": "${NGINX_IMAGE:-docker.m.daocloud.io/library/nginx:1.27-alpine}",
                            "NPM_REGISTRY": "${NPM_REGISTRY:-https://registry.npmmirror.com}",
                            "VITE_API_BASE_URL": "${VITE_API_BASE_URL:-}",
                        },
                    },
                    "environment": {"WEB_SERVICE_NAME": frontend},
                },
                postgres: {
                    "x-platform-template": "postgres",
                    "container_name": f"mj_{slug}_postgres",
                    "environment": {"POSTGRES_USER": database_user, "POSTGRES_DB": database_name},
                    "volumes": [f"{database_volume}:/var/lib/postgresql/data"],
                    "networks": [database_network],
                },
            },
            "networks": {
                edge_network: _network_definition(f"mj_program_{slug}_edge", edge_subnet),
                database_network: _network_definition(
                    f"mj_program_{slug}_db",
                    database_subnet,
                    internal=True,
                ),
            },
            "volumes": {database_volume: {}},
        },
    }


def _backend_files(app_id: str, name: str) -> dict[str, str]:
    slug = app_id.replace("-", "_")
    api_module = _python_api_module(app_id)
    database_name = _postgres_identifier(app_id, "db")
    database_user = _postgres_identifier(app_id, "user")
    dockerfile = f'''ARG PYTHON_IMAGE=docker.m.daocloud.io/library/python:3.11-slim
FROM ${{PYTHON_IMAGE}}

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_NO_CACHE_DIR=1
WORKDIR /app

ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ARG PIP_TRUSTED_HOST=mirrors.aliyun.com
ENV PIP_INDEX_URL=${{PIP_INDEX_URL}}
ENV PIP_TRUSTED_HOST=${{PIP_TRUSTED_HOST}}

COPY apps/{app_id}/backend/requirements.txt /tmp/requirements.txt
RUN python -m pip install --upgrade pip && python -m pip install -r /tmp/requirements.txt
COPY apps/{app_id}/backend /app
COPY packages/platform-backend/platform_auth /app/platform_auth
COPY docker/backend/sitecustomize.py /app/sitecustomize.py
COPY docker/backend/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /app/staticfiles

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
CMD ["gunicorn", "mj_backend.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
'''
    manage = '''#!/usr/bin/env python3
import os
import sys
from pathlib import Path


def main() -> None:
    for parent in Path(__file__).resolve().parents:
        shared_package = parent / "packages" / "platform-backend"
        if shared_package.is_dir():
            sys.path.insert(0, str(shared_package))
            break
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
'''
    settings = f'''import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-{app_id}-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [value.strip() for value in os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",") if value.strip()]
CSRF_TRUSTED_ORIGINS = [value.strip() for value in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if value.strip()]
CORS_ALLOWED_ORIGINS = [value.strip() for value in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if value.strip()]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "{api_module}",
]
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "{api_module}.platform.SameOriginWriteMiddleware",
    "{api_module}.platform.AuthTokenMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "mj_backend.urls"
TEMPLATES = [{{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {{"context_processors": [
        "django.template.context_processors.debug",
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]}},
}}]
WSGI_APPLICATION = "mj_backend.wsgi.application"
ASGI_APPLICATION = "mj_backend.asgi.application"

if os.getenv("DB_ENGINE", "sqlite").strip().lower() in {{"postgres", "postgresql", "django.db.backends.postgresql"}}:
    DATABASES = {{"default": {{
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "{database_name}"),
        "USER": os.getenv("DB_USER", "{database_user}"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }}}}
else:
    DATABASES = {{"default": {{
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.getenv("SQLITE_NAME", ":memory:"),
    }}}}

if os.getenv("DJANGO_DISABLE_LOCAL_APP_MIGRATIONS", "0") == "1":
    MIGRATION_MODULES = {{"{api_module}": None}}
AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", BASE_DIR / "staticfiles"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
CORS_ALLOW_ALL_ORIGINS = os.getenv("CORS_ALLOW_ALL_ORIGINS", "1" if DEBUG else "0") == "1" and not CORS_ALLOWED_ORIGINS
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
'''
    platform = f'''from pathlib import Path
import sys


try:
    from platform_auth.middleware import AuthTokenMiddleware as PlatformAuthTokenMiddleware
    from platform_auth.security import SameOriginWriteMiddleware as PlatformSameOriginWriteMiddleware
except ModuleNotFoundError as exc:
    if exc.name != "platform_auth":
        raise
    for parent in Path(__file__).resolve().parents:
        shared_package = parent / "packages" / "platform-backend"
        if shared_package.is_dir():
            sys.path.insert(0, str(shared_package))
            break
    else:
        raise
    from platform_auth.middleware import AuthTokenMiddleware as PlatformAuthTokenMiddleware
    from platform_auth.security import SameOriginWriteMiddleware as PlatformSameOriginWriteMiddleware


class SameOriginWriteMiddleware(PlatformSameOriginWriteMiddleware):
    # TLS terminates before the platform gateway. Accept only public origins
    # already listed in CSRF_TRUSTED_ORIGINS when the app sees the HTTP hop.
    allow_trusted_origins = True


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "{app_id}-backend"
    public_paths = PlatformAuthTokenMiddleware.public_paths | {{
        "/api/{app_id}/health/",
        "/api/{app_id}/health/live",
        "/api/{app_id}/health/ready",
    }}
'''
    return {
        "backend/Dockerfile": dockerfile,
        "backend/requirements.txt": "Django>=5.2.16,<5.3\ndjango-cors-headers>=4.9.0,<5\npsycopg[binary]>=3.3.4,<4\ngunicorn==23.0.0\n",
        "backend/manage.py": manage,
        "backend/mj_backend/__init__.py": "",
        "backend/mj_backend/settings.py": settings,
        "backend/mj_backend/urls.py": f'''from django.urls import include, path

from {api_module}.views import health, health_live, health_ready


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/health/live", health_live, name="health-live"),
    path("api/health/ready", health_ready, name="health-ready"),
    path("api/{app_id}/", include("{api_module}.urls")),
]
''',
        "backend/mj_backend/wsgi.py": '''import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
application = get_wsgi_application()
''',
        "backend/mj_backend/asgi.py": '''import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mj_backend.settings")
application = get_asgi_application()
''',
        f"backend/{api_module}/__init__.py": "",
        f"backend/{api_module}/apps.py": f'''from django.apps import AppConfig


class AppApiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "{api_module}"
''',
        f"backend/{api_module}/models.py": "from django.db import models\n",
        f"backend/{api_module}/platform.py": platform,
        f"backend/{api_module}/views.py": '''from django.db import connection
from django.http import JsonResponse


def health(_request):
    return JsonResponse({"ok": True})


def health_live(_request):
    return JsonResponse({"ok": True})


def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({
            "ok": False,
            "code": "DATABASE_UNAVAILABLE",
            "database": "unavailable",
        }, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


def session(request):
    return JsonResponse({
        "ok": True,
        "userId": request.auth_user_id,
        "name": request.auth_user_name,
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
    })
''',
        f"backend/{api_module}/urls.py": '''from django.urls import path

from .views import health, health_live, health_ready, session


urlpatterns = [
    path("health/", health, name="app-health"),
    path("health/live", health_live, name="app-health-live"),
    path("health/ready", health_ready, name="app-health-ready"),
    path("session/", session, name="session"),
]
''',
        f"backend/{api_module}/tests.py": f'''import json
from unittest.mock import patch

from django.http import JsonResponse
from django.test import RequestFactory, TestCase

from .platform import SameOriginWriteMiddleware


class AppPlatformTests(TestCase):
    def test_health_endpoints_are_public(self):
        for path in (
            "/api/health/",
            "/api/health/live",
            "/api/health/ready",
            "/api/{app_id}/health/",
            "/api/{app_id}/health/live",
            "/api/{app_id}/health/ready",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["ok"])

    def test_readiness_reports_database_failure(self):
        for path in ("/api/health/ready", "/api/{app_id}/health/ready"):
            with self.subTest(path=path):
                with patch(
                    "{api_module}.views.connection.cursor",
                    side_effect=RuntimeError("database unavailable"),
                ):
                    response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "DATABASE_UNAVAILABLE")

    def test_app_health_public_paths_are_exact(self):
        response = self.client.get("/api/{app_id}/health/ready/extra")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_cross_origin_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({{"ok": True}}))
        request = RequestFactory().post(
            "/api/{app_id}/session/",
            HTTP_HOST="platform.example.test",
            HTTP_ORIGIN="https://other.example.test",
            HTTP_SEC_FETCH_SITE="cross-site",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")
''',
        f"backend/{api_module}/migrations/__init__.py": "",
    }


def _frontend_files(app_id: str, name: str) -> dict[str, str]:
    package_name = f"mj-{app_id}-frontend"
    escaped_name = html_escape(name)
    package = {
        "name": package_name,
        "private": True,
        "version": "0.0.1",
        "type": "module",
        "scripts": {"build": "vite build", "dev": "vite"},
        "dependencies": FRONTEND_DEPENDENCIES,
        "devDependencies": FRONTEND_DEV_DEPENDENCIES,
    }
    return {
        "frontend/package.json": json.dumps(package, indent=2) + "\n",
        "frontend/Dockerfile": f'''ARG NODE_IMAGE=docker.m.daocloud.io/library/node:22-alpine
ARG NGINX_IMAGE=docker.m.daocloud.io/library/nginx:1.27-alpine
FROM ${{NODE_IMAGE}} AS build
WORKDIR /app
ARG NPM_REGISTRY=https://registry.npmmirror.com
COPY apps/{app_id}/frontend/package.json apps/{app_id}/frontend/package-lock.json ./
RUN npm config set registry "${{NPM_REGISTRY}}" && npm ci
COPY apps/{app_id}/frontend ./
COPY packages/platform-ui /platform-ui
ARG VITE_API_BASE_URL=
ENV VITE_API_BASE_URL=${{VITE_API_BASE_URL}}
RUN npm run build

FROM ${{NGINX_IMAGE}}
COPY apps/{app_id}/frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
''',
        "frontend/nginx.conf": f'''server {{
    listen 80;
    server_name _;
    root /usr/share/nginx/html;
    index index.html;

    gzip on;
    gzip_types text/plain text/css application/json application/javascript application/xml image/svg+xml;

    location /assets/ {{
        try_files $uri =404;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }}

    location ~ ^/{app_id}/assets/(.+)$ {{
        try_files /assets/$1 =404;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }}

    location = /{app_id} {{
        try_files /index.html =404;
        add_header Cache-Control "no-store, no-cache, must-revalidate" always;
    }}

    location /{app_id}/ {{
        try_files $uri $uri/ /index.html;
        add_header Cache-Control "no-store, no-cache, must-revalidate" always;
    }}

    location / {{
        try_files $uri $uri/ /index.html;
        add_header Cache-Control "no-store, no-cache, must-revalidate" always;
    }}
}}
''',
        "frontend/vite.config.ts": f'''import {{ defineConfig }} from "vite";
import fs from "fs";
import path from "path";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";

const sharedUiPath = path.resolve(__dirname, "../../../packages/platform-ui/src");
const platformUiPath = fs.existsSync(sharedUiPath) ? sharedUiPath : "/platform-ui/src";
const localNodeModulesPath = path.resolve(__dirname, "node_modules");

export default defineConfig({{
  base: "/{app_id}/",
  plugins: [vue(), tailwindcss()],
  resolve: {{
    alias: {{
      "@": path.resolve(__dirname, "./src"),
      "@platform-ui": platformUiPath,
      "@lucide/vue": path.resolve(localNodeModulesPath, "@lucide/vue/dist/esm/lucide-vue.mjs"),
      "vue": path.resolve(localNodeModulesPath, "vue/dist/vue.runtime.esm-bundler.js"),
    }},
    dedupe: ["vue", "@lucide/vue"],
  }},
  server: {{ host: "0.0.0.0", fs: {{ allow: [path.resolve(__dirname, "../../.."), "/platform-ui"] }} }},
}});
''',
        "frontend/index.html": f'''<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{escaped_name}</title>
  </head>
  <body>
    <div id="app"></div>
    <script type="module" src="/src/main.js"></script>
  </body>
</html>
''',
        "frontend/src/config.js": '''const configuredApiBase = String(import.meta.env.VITE_API_BASE_URL || "").trim();
export const API_BASE_URL = configuredApiBase || window.location.origin;
''',
        "frontend/src/session.js": '''import { createPlatformSessionStore } from "@platform-ui";
import { API_BASE_URL } from "@/config";

const sessionStore = createPlatformSessionStore({ apiBaseUrl: API_BASE_URL });
export const {
  LOGIN_SESSION_KEY,
  LOGIN_SESSION_CHANGE_EVENT,
  loadLoginSession,
  saveLoginSession,
  clearLoginSession,
  validateLoginSession,
  logoutLoginSession,
  applyAuthTokenRefreshFromResponse,
} = sessionStore;
''',
        "frontend/src/api.js": '''import { createPlatformApiClient } from "@platform-ui";
import { API_BASE_URL } from "@/config";
import * as sessionStore from "@/session";

export const { apiFetchRaw, apiGet, apiPost, apiPatch, apiPut, apiUpload, apiDelete } =
  createPlatformApiClient({ apiBaseUrl: API_BASE_URL, sessionStore });
''',
        "frontend/src/main.js": '''import { createApp } from "vue";
import App from "./App.vue";
import "./styles.css";

createApp(App).mount("#app");
''',
        "frontend/src/App.vue": f'''<script setup>
import {{ onMounted, ref }} from "vue";
import {{ LogOut, RefreshCw }} from "@lucide/vue";

import {{ apiGet }} from "@/api";
import {{ loadLoginSession, logoutLoginSession, saveLoginSession, validateLoginSession }} from "@/session";

const session = ref(loadLoginSession());
const loading = ref(true);
const error = ref("");

async function refresh() {{
  loading.value = true;
  error.value = "";
  try {{
    const validated = await validateLoginSession(session.value);
    saveLoginSession({{ ...(session.value || {{}}), ...validated }}, {{ broadcast: false }});
    session.value = await apiGet("/api/{app_id}/session/");
  }} catch (reason) {{
    error.value = reason instanceof Error ? reason.message : "Request failed";
  }} finally {{
    loading.value = false;
  }}
}}

async function logout() {{
  await logoutLoginSession();
  window.location.assign("/auth/");
}}

onMounted(refresh);
</script>

<template>
  <div class="shell">
    <header>
      <a href="/" class="brand">{escaped_name}</a>
      <div class="actions">
        <button type="button" title="Refresh" aria-label="Refresh" @click="refresh"><RefreshCw :size="18" /></button>
        <button type="button" title="Log out" aria-label="Log out" @click="logout"><LogOut :size="18" /></button>
      </div>
    </header>
    <main>
      <p class="eyebrow">{app_id}</p>
      <h1>{escaped_name}</h1>
      <p v-if="loading" class="status">Loading...</p>
      <p v-else-if="error" class="error">{{{{ error }}}}</p>
      <dl v-else>
        <div><dt>User</dt><dd>{{{{ session?.name || session?.userId }}}}</dd></div>
        <div><dt>Actor</dt><dd>{{{{ session?.actorName || session?.actorUserId || "Direct" }}}}</dd></div>
      </dl>
    </main>
  </div>
</template>
''',
        "frontend/src/styles.css": '''@import "tailwindcss";

:root { font-family: Inter, "PingFang SC", sans-serif; color: #18201d; background: #f4f6f5; }
* { box-sizing: border-box; }
body { margin: 0; }
button, a { font: inherit; }
.shell { min-height: 100vh; }
header { height: 58px; padding: 0 24px; display: flex; align-items: center; justify-content: space-between; background: #fff; border-bottom: 1px solid #d9dfdc; }
.brand { color: inherit; font-weight: 700; text-decoration: none; }
.actions { display: flex; gap: 8px; }
button { width: 36px; height: 36px; display: grid; place-items: center; border: 1px solid #c9d1cd; border-radius: 6px; color: #24312b; background: #fff; cursor: pointer; }
button:hover { background: #edf2ef; }
main { width: min(760px, calc(100% - 32px)); margin: 72px auto; }
.eyebrow { color: #a24732; font-size: 12px; font-weight: 700; text-transform: uppercase; }
h1 { margin: 8px 0 32px; font-size: 34px; letter-spacing: 0; }
dl { border-top: 1px solid #cfd7d3; }
dl div { display: grid; grid-template-columns: 120px 1fr; gap: 24px; padding: 16px 0; border-bottom: 1px solid #cfd7d3; }
dt { color: #607069; }
dd { margin: 0; font-weight: 600; }
.status { color: #607069; }
.error { color: #a1332d; }
''',
    }


def _agents_file(app_id: str) -> str:
    return f'''# App Development Rules

These rules apply to `apps/{app_id}/`.

- First read `../../skills/mj-platform-standards/SKILL.md` and its task-specific references. Reuse the generated template controls, permission layout, tokens and navigation guards when building real features.
- Keep routine implementation changes inside `apps/{app_id}/`.
- Integrate with other Apps only through documented APIs. Do not import their internals or connect to their databases.
- Do not modify root `compose.yaml`, `docker/gateway/nginx.conf`, `apps/auth/`, or `apps/portal/` for this App.
- Declare this App's services, routes, networks, volumes, and Secret mounts in `app.manifest.yaml`.
- Record details must use the shared `PlatformDetailDrawer` and keep the drawer presentation as the default. Use a full-page detail only when the App explicitly documents that exception.
- Custom Vue backdrops must use `v-backdrop-dismiss` from `@platform-ui/backdrop-dismiss.js`. Dismiss only after the same pointer presses and releases on the backdrop; never close with bare `@click.self` or `pointerup`. Keep existing unsaved-change and busy-state guards.
- After changing Django models, run `makemigrations` and commit the generated migration files with the model changes.
- Package handoff with `python3 scripts/package_app.py {app_id} --base {TASK_BASE_REF_PLACEHOLDER}` (Windows: `py -3 scripts/package_app.py {app_id} --base {TASK_BASE_REF_PLACEHOLDER}`), replacing the placeholder with the exact tag or commit assigned by the platform owner; never send local Secret, database, upload, cache or build directories.
- Changes outside this App require an explicit platform-level reason and user approval.
'''


def _readme(app_id: str, name: str) -> str:
    return f'''# {name}

App ID: `{app_id}`.

## Start Here

- Read `../../skills/mj-platform-standards/SKILL.md` before development. This is the platform standards entrypoint; retain documented App-specific permission semantics.
- `frontend/src/platform-tokens.css` owns visual parameters. The scaffold copies the canonical starter source, including permission layout, filter menus and unsaved-change guards.
- `frontend/src/App.vue` owns the platform shell, navigation and page switching.
- `frontend/src/components/examples/` contains the working table, instance-field examples, filters, detail drawer, history and recycle-bin example.
- Record details use the shared `PlatformDetailDrawer` by default: keep the list visible behind the right-side drawer. A full-page detail is an explicit exception, not a replacement for the template interaction.
- Custom Vue backdrops import `backdropDismiss as vBackdropDismiss` from `@platform-ui/backdrop-dismiss.js` and bind `v-backdrop-dismiss="requestClose"` to the actual mask. Both press and release must occur on that mask; do not add a separate click-to-close handler. Keep the existing unsaved-change and busy-state guards in `requestClose`.
- `frontend/src/components/AdminPermissionSettings.vue` contains the Auth organization based administrator assignment page.
- `backend/{_python_api_module(app_id)}/models.py`, `views.py`, `permissions.py` and `urls.py` contain the matching example data and permission APIs.
- Rename or replace the example feature deliberately; keep its loading, error, unsaved-change, history and recycle-bin interaction patterns when building real pages.
- Edit `frontend/src/styles.css` for App-specific layout and responsive rules; reuse `platform-tokens.css` for the platform palette and control dimensions.
- Keep routine work inside `apps/{app_id}/`; leave `api.js`, `session.js` and `config.js` unchanged unless the App's API or login integration really changes.

## Validate

Run from the repository root:

```bash
python3 scripts/appctl.py secrets ensure --app {app_id}
python3 scripts/appctl.py check
```

## Backend

Create one isolated Python environment for this App from the repository root.

Linux / macOS:

```bash
python3 -m venv .local/venvs/{app_id}
.local/venvs/{app_id}/bin/python -m pip install -r apps/{app_id}/backend/requirements.txt
.local/venvs/{app_id}/bin/python apps/{app_id}/backend/manage.py makemigrations
.local/venvs/{app_id}/bin/python apps/{app_id}/backend/manage.py makemigrations --check --dry-run
.local/venvs/{app_id}/bin/python apps/{app_id}/backend/manage.py check
.local/venvs/{app_id}/bin/python apps/{app_id}/backend/manage.py test
```

Windows PowerShell:

```powershell
py -3 -m venv .local/venvs/{app_id}
./.local/venvs/{app_id}/Scripts/python.exe -m pip install -r apps/{app_id}/backend/requirements.txt
$AppPython = (Resolve-Path ./.local/venvs/{app_id}/Scripts/python.exe).Path
& $AppPython apps/{app_id}/backend/manage.py makemigrations
& $AppPython apps/{app_id}/backend/manage.py makemigrations --check --dry-run
& $AppPython apps/{app_id}/backend/manage.py check
& $AppPython apps/{app_id}/backend/manage.py test
```

Commit generated migration files together with every model change. Host-side checks use an in-memory SQLite database and must not be treated as a production migration test. `app-deploy` runs migrations against the App's Docker PostgreSQL database; the handoff packager rejects any file-based local database left in the App source.

## Frontend

```bash
npm --prefix apps/{app_id}/frontend ci
npm --prefix apps/{app_id}/frontend run build
```

## Package For Handoff

Run from the repository root after validation:

```bash
python3 scripts/package_app.py {app_id} --base {TASK_BASE_REF_PLACEHOLDER}
```

Windows PowerShell:

```powershell
py -3 scripts/package_app.py {app_id} --base {TASK_BASE_REF_PLACEHOLDER}
```

Replace `{TASK_BASE_REF_PLACEHOLDER}` with the exact tag or commit assigned by the platform owner. Packaging checks committed, staged, unstaged and untracked changes and rejects anything outside `apps/{app_id}/`. Send the generated `export/{app_id}.app.zip`, its printed SHA-256, the assigned platform baseline, and the test results. Do not manually archive local Secret, database, upload, cache or build directories.

## Deploy

Linux developers must explicitly deploy with `local.env.docker`:

```bash
bash scripts/app-deploy.sh {app_id} local.env.docker
```

Windows PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File ./scripts/app-deploy.ps1 -AppId {app_id} -EnvFileName local.env.docker
```

macOS with PowerShell 7:

```bash
pwsh -NoProfile -File ./scripts/app-deploy.ps1 -AppId {app_id} -EnvFileName local.env.docker
```

The Linux shell script depends on Linux Bash, `flock` and `timeout`; do not use it on macOS.

Platform maintainers deploy the accepted package on the target machine with `server.env.docker`. Developers must never receive or use the server environment file, production Secrets or production data.
'''


def _read_lock_template(package_name: str) -> str:
    if not FRONTEND_LOCK_TEMPLATE.is_file():
        raise ManifestError(f"Canonical frontend lockfile is missing: {FRONTEND_LOCK_TEMPLATE}")
    try:
        lock = json.loads(FRONTEND_LOCK_TEMPLATE.read_text(encoding="utf-8"))
        root_package = lock["packages"][""]
        packages = lock["packages"]
        if root_package.get("dependencies") != FRONTEND_DEPENDENCIES:
            raise ManifestError("Canonical frontend lockfile dependencies do not match the scaffold package")
        if root_package.get("devDependencies") != FRONTEND_DEV_DEPENDENCIES:
            raise ManifestError("Canonical frontend lockfile devDependencies do not match the scaffold package")
        if "node_modules/lucide-vue-next" in packages:
            raise ManifestError("Canonical frontend lockfile still contains deprecated lucide-vue-next")
        if packages["node_modules/@lucide/vue"].get("version") != FRONTEND_DEPENDENCIES["@lucide/vue"]:
            raise ManifestError("Canonical frontend lockfile contains the wrong @lucide/vue version")
        tar_version = tuple(
            int(part)
            for part in packages["node_modules/tar"]["version"].split("-", 1)[0].split(".")
        )
        if tar_version < (7, 5, 22):
            raise ManifestError("Canonical frontend lockfile contains vulnerable tar <= 7.5.20")
        lock["name"] = package_name
        root_package["name"] = package_name
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ManifestError("Canonical frontend lockfile is invalid") from exc
    return json.dumps(lock, indent=2) + "\n"


def _read_starter_blueprint(relative_path: Path) -> str:
    path = STARTER_BLUEPRINT_DIR / relative_path
    if not path.is_file() or path.is_symlink():
        raise ManifestError(
            f"Canonical starter App blueprint file is missing or invalid: {path}"
        )
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ManifestError(
            f"Canonical starter App blueprint file is not valid UTF-8: {path}"
        ) from exc


def _transform_starter_backend(content: str, *, app_id: str) -> str:
    api_module = _python_api_module(app_id)
    return (
        content
        .replace("starter_app_api", api_module)
        .replace("0002_starterappexamplerecord", "0002_app_example_record")
        .replace("StarterApp", "App")
        .replace("starterapp", "app")
        .replace("starter_app_", "app_")
        .replace("starter_", "app_")
        .replace("starter-app", app_id)
    )


def _starter_backend_files(app_id: str) -> dict[str, str]:
    api_module = _python_api_module(app_id)
    files = {
        f"backend/{api_module}/{filename}": _transform_starter_backend(
            _read_starter_blueprint(Path("backend") / "starter_app_api" / filename),
            app_id=app_id,
        )
        for filename in STARTER_BACKEND_BLUEPRINT_FILES
    }

    migrations_directory = STARTER_BLUEPRINT_DIR / "backend" / "starter_app_api" / "migrations"
    migration_paths = sorted(migrations_directory.glob("*.py"))
    if not migration_paths:
        raise ManifestError(
            f"Canonical starter App blueprint migrations are missing: {migrations_directory}"
        )
    for migration_path in migration_paths:
        if not migration_path.is_file() or migration_path.is_symlink():
            raise ManifestError(
                f"Canonical starter App blueprint migration is invalid: {migration_path}"
            )
        filename = migration_path.name.replace(
            "starterappexamplerecord",
            "app_example_record",
        )
        files[f"backend/{api_module}/migrations/{filename}"] = _transform_starter_backend(
            _read_starter_blueprint(
                Path("backend") / "starter_app_api" / "migrations" / migration_path.name
            ),
            app_id=app_id,
        )
    return files


def _transform_starter_frontend(content: str, *, app_id: str, name: str) -> str:
    app_id_placeholder = "__SCAFFOLD_APP_ID__"
    history_key = f"__{app_id.replace('-', '_')}HistoryIndex"
    return (
        content
        .replace("__starterAppHistoryIndex", history_key)
        .replace("starter-app", app_id_placeholder)
        .replace("starter-", "app-")
        .replace("新应用模板", html_escape(name))
        .replace(app_id_placeholder, app_id)
    )


def _starter_frontend_files(app_id: str, name: str) -> dict[str, str]:
    source_directory = STARTER_BLUEPRINT_DIR / "frontend" / "src"
    if not source_directory.is_dir() or source_directory.is_symlink():
        raise ManifestError(
            f"Canonical starter App frontend blueprint is missing or invalid: {source_directory}"
        )
    source_paths = sorted(path for path in source_directory.rglob("*") if path.is_file())
    if not source_paths:
        raise ManifestError(
            f"Canonical starter App frontend blueprint is empty: {source_directory}"
        )
    files: dict[str, str] = {}
    for source_path in source_paths:
        if source_path.is_symlink():
            raise ManifestError(
                f"Canonical starter App frontend blueprint file cannot be a symlink: {source_path}"
            )
        relative_path = source_path.relative_to(source_directory)
        files[f"frontend/src/{relative_path.as_posix()}"] = _transform_starter_frontend(
            _read_starter_blueprint(Path("frontend") / "src" / relative_path),
            app_id=app_id,
            name=name,
        )
    return files


def scaffold_app(
    root: Path,
    *,
    app_id: str,
    name: str,
    description: str = "",
    icon: str = "PanelsTopLeft",
    order: int = 100,
    existing_manifests: list[LoadedManifest] | None = None,
) -> Path:
    root = root.resolve()
    app_id = _require_string(app_id, "scaffold.app").lower()
    if not APP_ID_RE.fullmatch(app_id):
        raise ManifestError(f"Invalid app id: {app_id!r}")
    name = _require_string(name, "scaffold.name")
    description = _require_string(description, "scaffold.description", allow_empty=True)
    icon = _require_string(icon, "scaffold.icon")
    order = _require_int(order, "scaffold.order")
    apps_dir = root / "apps"
    if not apps_dir.is_dir():
        raise ManifestError("Repository apps directory does not exist")
    target = apps_dir / app_id
    if target.exists() or target.is_symlink():
        raise ManifestError(f"Target app directory already exists: apps/{app_id}")

    manifests = discover_manifests(root) if existing_manifests is None else list(existing_manifests)
    edge_subnet, database_subnet = _allocate_app_networks(manifests)
    package_name = f"mj-{app_id}-frontend"
    files = {
        "app.manifest.yaml": json.dumps(
            _manifest(
                app_id,
                name,
                description,
                icon,
                order,
                edge_subnet=edge_subnet,
                database_subnet=database_subnet,
            ),
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        "AGENTS.md": _agents_file(app_id),
        "README.md": _readme(app_id, name),
        **_backend_files(app_id, name),
        **_starter_backend_files(app_id),
        **_frontend_files(app_id, name),
        **_starter_frontend_files(app_id, name),
        "frontend/package-lock.json": _read_lock_template(package_name),
    }

    staging_root = Path(tempfile.mkdtemp(prefix=".app-scaffold-", dir=root))
    staged_app = staging_root / "apps" / app_id
    try:
        for relative_path, content in files.items():
            path = staged_app / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        os.chmod(staged_app / "backend" / "manage.py", 0o755)

        staged_manifest_path = staged_app / "app.manifest.yaml"
        raw_manifest = json.loads(staged_manifest_path.read_text(encoding="utf-8"))
        normalized = _validate_manifest(raw_manifest, staged_manifest_path)
        candidate = LoadedManifest(path=target / "app.manifest.yaml", data=normalized)
        combined = [*manifests, candidate]
        _validate_cross_manifest(combined)
        if manifests:
            validate_runtime_model(root, combined)
        os.replace(staged_app, target)
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)
    return target
