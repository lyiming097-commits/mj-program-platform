"""Settings overlay for the pinned, pre-consolidation image only."""
from mj_backend.settings import *  # noqa: F403

DEBUG = False
INSTALLED_APPS = [*INSTALLED_APPS, 'history_runtime.HistoryConfig']
MIDDLEWARE.insert(MIDDLEWARE.index('after_sales_api.platform.AuthTokenMiddleware') + 1,
                  'history_runtime.HistoryReadOnlyMiddleware')
# No shared Redis, sessions or business writes. Audit goes to container stdout.
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'history'}}
SESSION_ENGINE = 'django.contrib.sessions.backends.signed_cookies'
DATABASES['default']['OPTIONS'] = {'options': '-c default_transaction_read_only=on'}
