"""Connection-local domain selection, restored even after failed requests."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from django.db import connection, transaction
from . import BY_SLUG

_current = ContextVar('product_archive_domain', default=None)
_mutation = ContextVar('product_archive_mutation', default=None)
# A shared lock permits independent domain writers concurrently. The exclusive
# mode fences public compatibility writes, whose ORM row locks target identity
# rows instead of the physical rows locked by domain-local queries.
MUTATION_LOCK = (1346454593, 1)


def current_domain():
    return _current.get()


def installed():
    if current_domain() is not None:
        return True
    if connection.vendor != 'postgresql':
        return False
    with connection.cursor() as cursor:
        cursor.execute("SELECT to_regclass('pa_identity.module_state') IS NOT NULL")
        return cursor.fetchone()[0]


@contextmanager
def mutation_scope(*, local):
    """Acquire before business row locks; retain it until the transaction ends.

    Public multi-domain writers must use exclusive mode. Never upgrade a local
    writer after acquiring row locks: concurrent upgrades could deadlock.
    Maintenance writers using the public views must follow this same protocol.
    """
    mode = _mutation.get()
    if mode is not None:
        if mode == 'local' and not local:
            raise RuntimeError('Cannot upgrade a domain write to a shared-module write')
        yield
        return
    if not installed():
        yield
        return
    with transaction.atomic():
        with connection.cursor() as cursor:
            function = 'pg_advisory_xact_lock_shared' if local else 'pg_advisory_xact_lock'
            cursor.execute(f'SELECT {function}(%s,%s)', MUTATION_LOCK)
        token = _mutation.set('local' if local else 'public')
        try:
            yield
        finally:
            _mutation.reset(token)


@contextmanager
def storage_scope(slug=None):
    if slug is not None and slug not in BY_SLUG:
        raise ValueError('产品域不存在')
    if connection.vendor != 'postgresql':
        if slug is not None:
            raise RuntimeError('独立产品域需要 PostgreSQL')
        yield
        return
    schema = BY_SLUG[slug][1] if slug else 'public'
    token = _current.set(slug)
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_setting('search_path'), current_setting('mj.product_domain', true)")
                previous_path, previous_domain = cursor.fetchone()
                cursor.execute("SELECT set_config('search_path', %s, true), set_config('mj.product_domain', %s, true)",
                               [f'"{schema}", public' if slug else 'public', slug or ''])
            try:
                yield
            except BaseException:
                # Let atomic roll back first. Raw SQL errors can leave PostgreSQL
                # aborted without Django having set needs_rollback yet.
                raise
            else:
                if not connection.needs_rollback:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT set_config('search_path', %s, true), set_config('mj.product_domain', %s, true)",
                                       [previous_path, previous_domain or ''])
    finally:
        _current.reset(token)


def public_storage(function):
    """Shared services must see references and configuration in every module."""
    @wraps(function)
    def wrapped(*args, **kwargs):
        if current_domain() is None:
            return function(*args, **kwargs)
        with storage_scope():
            return function(*args, **kwargs)
    return wrapped


@contextmanager
def permission_scope(request, slug):
    """Permission caches must never survive a domain boundary."""
    names = ('_product_archive_permission_context', '_product_archive_managed_domain_names',
             '_product_archive_is_admin', '_price_workflow_settings')
    previous = {name: getattr(request, name) for name in names if hasattr(request, name)}
    for name in names:
        if hasattr(request, name):
            delattr(request, name)
    try:
        with storage_scope(slug):
            yield
    finally:
        for name in names:
            if hasattr(request, name):
                delattr(request, name)
        for name, value in previous.items():
            setattr(request, name, value)
