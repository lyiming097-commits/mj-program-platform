import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-procurement-management-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [
    value.strip()
    for value in os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",")
    if value.strip()
]
if 'procurement-management-backend' not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append('procurement-management-backend')
CSRF_TRUSTED_ORIGINS = [
    value.strip()
    for value in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if value.strip()
]
CORS_ALLOWED_ORIGINS = [
    value.strip()
    for value in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if value.strip()
]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "procurement_management_api",
]
MIDDLEWARE = [
    "procurement_management_api.settings.request_cache.SettingsReadCacheMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "procurement_management_api.platform.SameOriginWriteMiddleware",
    "procurement_management_api.platform.AuthTokenMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "mj_backend.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
WSGI_APPLICATION = "mj_backend.wsgi.application"
ASGI_APPLICATION = "mj_backend.asgi.application"
# Sales source evidence is bounded to one million characters after validation.
# Allow its UTF-8 / escaped JSON form through the multipart parser as well.
DATA_UPLOAD_MAX_MEMORY_SIZE = 8 * 1024 * 1024

if os.getenv("DB_ENGINE", "sqlite").strip().lower() in {
    "postgres",
    "postgresql",
    "django.db.backends.postgresql",
}:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "procurement_management_db"),
            "USER": os.getenv("DB_USER", "procurement_management_user"),
            "PASSWORD": os.getenv("DB_PASSWORD", ""),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
            "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "0" if DEBUG else "60")),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": os.getenv("SQLITE_NAME", ":memory:"),
        }
    }

if os.getenv("DJANGO_DISABLE_LOCAL_APP_MIGRATIONS", "0") == "1":
    MIGRATION_MODULES = {"procurement_management_api": None}
AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", BASE_DIR / "staticfiles"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
CORS_ALLOW_ALL_ORIGINS = (
    os.getenv("CORS_ALLOW_ALL_ORIGINS", "1" if DEBUG else "0") == "1"
    and not CORS_ALLOWED_ORIGINS
)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True

MEDIA_ROOT = Path(os.getenv("PROCUREMENT_MEDIA_ROOT", BASE_DIR / "media"))
# Only the backend-first preview stage may temporarily retain old clients.
# Formal cutover uses the default and rejects direct BOM purchase creation.
PRE_PURCHASE_REQUIRE_REGISTRATION = os.getenv("PROCUREMENT_PRE_PURCHASE_REQUIRE_REGISTRATION", "1") == "1"
PROCUREMENT_ATTACHMENT_MAX_BYTES = int(
    os.getenv("PROCUREMENT_ATTACHMENT_MAX_BYTES", "52428800")
)
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "procurement_management_api.shared.authentication.PlatformAuthentication"
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "procurement_management_api.shared.pagination.DomainPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "procurement_management_api.shared.errors.exception_handler",
}

# Dedicated operational timings; no identity, credentials or business payload is logged.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"stock_timing": {"class": "logging.StreamHandler"}},
    "loggers": {"procurement_management_api.inventory.stock_refresh": {
        "handlers": ["stock_timing"], "level": "INFO", "propagate": False,
    }, "procurement_management_api.warehouse_sync.history_cleanup": {
        "handlers": ["stock_timing"], "level": "INFO", "propagate": False,
    }},
}
