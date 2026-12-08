import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-dev-management-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = [value.strip() for value in os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",") if value.strip()]
if "dev-management-backend" not in ALLOWED_HOSTS and "*" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("dev-management-backend")
CSRF_TRUSTED_ORIGINS = [value.strip() for value in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if value.strip()]
CORS_ALLOWED_ORIGINS = [value.strip() for value in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if value.strip()]
PRODUCT_ARCHIVE_CATALOG_URL = os.getenv(
    "PRODUCT_ARCHIVE_CATALOG_URL",
    "http://product-archive-backend:8000/api/internal/product-catalog/",
)
PRODUCT_ARCHIVE_CATALOG_TIMEOUT_SECONDS = os.getenv("PRODUCT_ARCHIVE_CATALOG_TIMEOUT_SECONDS", "8")
DEV_MANAGEMENT_ATTACHMENT_MAX_UPLOAD_BYTES = int(
    os.getenv("DEV_MANAGEMENT_ATTACHMENT_MAX_UPLOAD_BYTES", "524288000")
)
DEV_MANAGEMENT_ATTACHMENT_TRANSFER_RATE_BYTES_PER_SECOND = int(
    os.getenv("DEV_MANAGEMENT_ATTACHMENT_TRANSFER_RATE_BYTES_PER_SECOND", "10485760")
)

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "redis://redis:6379/3")
CELERY_RESULT_BACKEND = None
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_DEFAULT_QUEUE = "dev_management_catalog"
CELERY_TASK_ROUTES = {
    "dev_management.maintain_weekly_reports": {"queue": "dev_management_maintenance"},
    "dev_management.refresh_product_catalog": {"queue": "dev_management_catalog"},
    "dev_management.purge_version_attachments": {"queue": "dev_management_maintenance"},
}
CELERY_BEAT_SCHEDULE = {
    "maintain-dev-management-weekly-reports": {"task": "dev_management.maintain_weekly_reports", "schedule": 60.0},
    "refresh-dev-management-product-catalog": {
        "task": "dev_management.refresh_product_catalog",
        "schedule": 300.0,
    },
    "purge-dev-management-version-attachments": {
        "task": "dev_management.purge_version_attachments",
        "schedule": 3600.0,
    },
}
CELERY_TASK_TIME_LIMIT = 110
CELERY_TASK_SOFT_TIME_LIMIT = 105
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "dev_management_api",
    "dev_management_api.platform_api",
    "dev_management_api.access",
    "dev_management_api.requirements",
    "dev_management_api.software_defects",
    "dev_management_api.projects",
    "dev_management_api.tasks",
    "dev_management_api.templates",
    "dev_management_api.catalogs",
    "dev_management_api.versions",
    "dev_management_api.attachments",
    "dev_management_api.audit",
]
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "dev_management_api.shared.middleware.SameOriginWriteMiddleware",
    "dev_management_api.shared.middleware.AuthTokenMiddleware",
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
        "NAME": os.getenv("DB_NAME", "dev_management_db"),
        "USER": os.getenv("DB_USER", "dev_management_user"),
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

if os.getenv("DJANGO_DISABLE_LOCAL_APP_MIGRATIONS", "0") == "1":
    MIGRATION_MODULES = {"dev_management_api": None}
AUTH_PASSWORD_VALIDATORS = []
LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", BASE_DIR / "staticfiles"))
MEDIA_ROOT = Path(os.getenv("DEV_MANAGEMENT_MEDIA_ROOT", BASE_DIR / "media"))
MEDIA_URL = os.getenv("DEV_MANAGEMENT_MEDIA_URL", "/dev-management-media/")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "dev_management_api.shared.authentication.PlatformAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "DEFAULT_PAGINATION_CLASS": "dev_management_api.shared.pagination.DomainPagination",
    "PAGE_SIZE": 20,
    "EXCEPTION_HANDLER": "dev_management_api.shared.exceptions.exception_handler",
}
CORS_ALLOW_ALL_ORIGINS = os.getenv("CORS_ALLOW_ALL_ORIGINS", "1" if DEBUG else "0") == "1" and not CORS_ALLOWED_ORIGINS
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
