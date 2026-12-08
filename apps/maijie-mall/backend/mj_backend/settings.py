import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-maijie-mall-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [value.strip() for value in os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",") if value.strip()]
_configured_csrf_origins = [
    value.strip() for value in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if value.strip()
]
# The gateway publishes the DingTalk web app on 4433 while forwarding requests
# to Django over the internal network. Keep the public origins trusted for
# cookie-authenticated writes when the container env omits this setting.
CSRF_TRUSTED_ORIGINS = _configured_csrf_origins or [
    "https://oa.hzmaijie.com",
    "https://oa.hzmaijie.com:4433",
]
CORS_ALLOWED_ORIGINS = [value.strip() for value in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if value.strip()]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "maijie_mall_api",
]
MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "maijie_mall_api.platform.SameOriginWriteMiddleware",
    "maijie_mall_api.platform.AuthTokenMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "mj_backend.urls"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.debug",
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
WSGI_APPLICATION = "mj_backend.wsgi.application"
ASGI_APPLICATION = "mj_backend.asgi.application"

if os.getenv("DB_ENGINE", "sqlite").strip().lower() in {"postgres", "postgresql", "django.db.backends.postgresql"}:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "maijie_mall_db"),
        "USER": os.getenv("DB_USER", "maijie_mall_user"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.getenv("SQLITE_NAME", ":memory:"),
    }}

_REDIS_URL = str(os.getenv("REDIS_URL", "") or "").strip()
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache" if _REDIS_URL else "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": _REDIS_URL or "maijie-mall-local-cache",
    },
}

if os.getenv("DJANGO_DISABLE_LOCAL_APP_MIGRATIONS", "0") == "1":
    MIGRATION_MODULES = {"maijie_mall_api": None}
SERVICE_NAME = os.getenv("SERVICE_NAME", "maijie-mall-backend").strip() or "maijie-mall-backend"
SOLUTION_ANOMALY_REVIEW_SERVICES = tuple(
    value.strip() for value in os.getenv("MALL_ANOMALY_REVIEW_SERVICES", "crm-backend").split(",") if value.strip()
)
AUTH_SERVICE_INTROSPECTION_SECRET = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
AUTH_SERVICE_VALIDATION_URL = os.getenv(
    "AUTH_SERVICE_VALIDATION_URL",
    "http://auth-backend:8000/api/internal/auth/service/validate",
).strip()
AUTH_INTROSPECTION_TIMEOUT_SECONDS = float(os.getenv("AUTH_INTROSPECTION_TIMEOUT_SECONDS", "3") or "3")
MALL_PUBLIC_BASE_URL = (
    os.getenv("MALL_PUBLIC_BASE_URL", "https://oa.hzmaijie.com:4433/maijie-mall").strip().rstrip("/")
    or "https://oa.hzmaijie.com:4433/maijie-mall"
)
AUTH_COOKIE_NAME = os.getenv("AUTH_COOKIE_NAME", "mj_auth_token").strip() or "mj_auth_token"
PRODUCT_ARCHIVE_CATALOG = {
    "BASE_URL": os.getenv(
        "PRODUCT_ARCHIVE_CATALOG_URL",
        "http://product-archive-backend:8000/api/internal/product-catalog/",
    ),
    "PRODUCTS_PATH": os.getenv("PRODUCT_ARCHIVE_CATALOG_PRODUCTS_PATH", "products/"),
    "TIMEOUT_SECONDS": float(os.getenv("PRODUCT_ARCHIVE_CATALOG_TIMEOUT_SECONDS", "8") or "8"),
    "CREATE_TIMEOUT_SECONDS": float(os.getenv("PRODUCT_ARCHIVE_PRODUCT_CREATE_TIMEOUT_SECONDS", "120") or "120"),
    "SYNC_INTERVAL_SECONDS": int(os.getenv("PRODUCT_ARCHIVE_CATALOG_SYNC_INTERVAL_SECONDS", "300") or "300"),
}
CRM_PROJECT_SOURCE = {
    "BASE_URL": os.getenv("CRM_PROJECT_SOURCE_URL", "http://crm-backend:8000/api/crm/"),
    "TIMEOUT_SECONDS": float(os.getenv("CRM_PROJECT_SOURCE_TIMEOUT_SECONDS", "8") or "8"),
    "SYNC_INTERVAL_SECONDS": int(os.getenv("CRM_PROJECT_SOURCE_SYNC_INTERVAL_SECONDS", "300") or "300"),
}
CRM_PROJECT_WRITEBACK = {
    "BASE_URL": os.getenv(
        "CRM_PROJECT_WRITEBACK_URL",
        "http://crm-backend:8000/api/internal/crm/v1/mall-projects",
    ),
    "TIMEOUT_SECONDS": float(os.getenv("CRM_PROJECT_WRITEBACK_TIMEOUT_SECONDS", "8") or "8"),
}
DEV_MANAGEMENT_REQUIREMENTS = {
    "BASE_URL": os.getenv(
        "DEV_MANAGEMENT_REQUIREMENTS_URL",
        "http://dev-management-backend:8000/internal/dev-management/v1/mall-requirements",
    ),
    "TIMEOUT_SECONDS": float(os.getenv("DEV_MANAGEMENT_REQUIREMENTS_TIMEOUT_SECONDS", "12") or "12"),
}
AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", BASE_DIR / "staticfiles"))
MEDIA_URL = "/maijie-mall-media/"
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT", BASE_DIR / "media"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
CORS_ALLOW_ALL_ORIGINS = os.getenv("CORS_ALLOW_ALL_ORIGINS", "1" if DEBUG else "0") == "1" and not CORS_ALLOWED_ORIGINS
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
