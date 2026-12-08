"""Slow-request diagnostics containing timings and route templates only."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
from pathlib import Path
import re
from time import perf_counter

from django.conf import settings
from django.db import connection

logger = logging.getLogger('form_designer.performance')
_timing = ContextVar('approval_request_timing', default=None)
_routes = {row[1] for row in json.loads(Path(__file__).with_name('route_specs.json').read_text())}
_routes.update({'session', 'auth/me', 'portal/home', 'users/directory', 'departments/directory',
    'permissions', 'permissions/directory', 'category-supervisors', 'workflow-categories',
    'workflow-category-settings', 'workflow-category-settings/lifecycle', 'workflow-personnel',
    'workflow-personnel/assignees', 'workflow-audit', 'uploads', 'uploads/{id}',
    'uploads/{id}/content', 'workflows/{id}/name', 'approval-drafts/{id}',
    'health', 'health/live', 'health/ready'})
_patterns = [(route, re.compile('^' + re.sub(r'\{\w+\}', '[^/]+', route) + '$'))
             for route in sorted(_routes, key=lambda route: ('{' in route, route))]


def route_template(path):
    resource = path.removeprefix('/api/form-designer/').rstrip('/')
    return next((route for route, pattern in _patterns if pattern.fullmatch(resource)), '<unknown>')


@contextmanager
def organization_timing():
    stats = _timing.get()
    if stats is None:
        yield
        return
    started = perf_counter()
    try:
        yield
    finally:
        stats['organization_calls'] += 1
        stats['organization_ms'] += (perf_counter() - started) * 1000


class RequestTimingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        stats = {'sql_count': 0, 'sql_ms': 0.0, 'organization_calls': 0, 'organization_ms': 0.0}
        token = _timing.set(stats)
        started = perf_counter()
        response = None

        def measure_sql(execute, sql, params, many, context):
            before = perf_counter()
            try:
                return execute(sql, params, many, context)
            finally:
                stats['sql_count'] += 1
                stats['sql_ms'] += (perf_counter() - before) * 1000

        try:
            with connection.execute_wrapper(measure_sql):
                response = self.get_response(request)
            return response
        finally:
            elapsed = (perf_counter() - started) * 1000
            _timing.reset(token)
            if elapsed >= getattr(settings, 'APPROVAL_SLOW_REQUEST_MS', 500):
                logger.warning('approval_slow_request %s', json.dumps({
                    'method': request.method if request.method in {'GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS'} else 'OTHER',
                    'route': route_template(request.path),
                    'status': response.status_code if response is not None else 500,
                    'total_ms': round(elapsed, 2),
                    **{key: round(value, 2) for key, value in stats.items()},
                }))
