"""Cache policy only within one request; never leak settings between identities or saves."""
from .resolver import settings_read_scope


class SettingsReadCacheMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        with settings_read_scope():
            return self.get_response(request)
