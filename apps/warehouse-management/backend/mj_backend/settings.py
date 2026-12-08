import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", "dev-only-warehouse-management-secret")
DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"
# Disabled only during frontend preview to keep the previous name-only client usable.
WAREHOUSE_MANAGER_AUTH_REQUIRED = os.getenv("WAREHOUSE_MANAGER_AUTH_REQUIRED", "1") != "0"
ALLOWED_HOSTS = [value.strip() for value in os.getenv("DJANGO_ALLOWED_HOSTS", "*").split(",") if value.strip()]
CSRF_TRUSTED_ORIGINS = [value.strip() for value in os.getenv("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if value.strip()]
CORS_ALLOWED_ORIGINS = [value.strip() for value in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",") if value.strip()]

INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "corsheaders",
    "rest_framework",
    "warehouse_management_api.apps.AppApiConfig",
    "warehouse_management_api.companies.apps.CompaniesConfig",
    "warehouse_management_api.access.apps.AccessConfig",
    "warehouse_management_api.master_data.apps.MasterDataConfig",
    "warehouse_management_api.source_documents.apps.SourceDocumentsConfig",
    "warehouse_management_api.inventory.apps.InventoryConfig",
    "warehouse_management_api.operations.apps.OperationsConfig",
    "warehouse_management_api.configuration.apps.ConfigurationConfig",
    'warehouse_management_api.integrations.procurement.apps.ProcurementIntegrationConfig',
]
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "warehouse_management_api.platform.SameOriginWriteMiddleware",
    "warehouse_management_api.platform.AuthTokenMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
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
    ]},
}]
WSGI_APPLICATION = "mj_backend.wsgi.application"
ASGI_APPLICATION = "mj_backend.asgi.application"

if os.getenv("DB_ENGINE", "sqlite").strip().lower() in {"postgres", "postgresql", "django.db.backends.postgresql"}:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.getenv("DB_NAME", "warehouse_management_db"),
        "USER": os.getenv("DB_USER", "warehouse_management_user"),
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": os.getenv("DB_HOST", "localhost"),
        "PORT": os.getenv("DB_PORT", "5432"),
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "0" if DEBUG else "60")),
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.getenv("SQLITE_NAME", ":memory:"),
    }}

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = Path(os.getenv("STATIC_ROOT", BASE_DIR / "staticfiles"))
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "warehouse_management_api.platform_api.authentication.PlatformAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "EXCEPTION_HANDLER": "warehouse_management_api.platform_api.exceptions.exception_handler",
    "UNAUTHENTICATED_USER": None,
}
CORS_ALLOW_ALL_ORIGINS = os.getenv("CORS_ALLOW_ALL_ORIGINS", "1" if DEBUG else "0") == "1" and not CORS_ALLOWED_ORIGINS
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
USE_X_FORWARDED_HOST = True
