"""Reuse immutable inputs only during a production GET; commands always read afresh."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy

_cache = ContextVar('production_read_cache', default=None)


def in_read_scope():
    return _cache.get() is not None


@contextmanager
def production_read_scope():
    token = _cache.set({})
    try:
        yield
    finally:
        _cache.reset(token)


def read_once(key, read, *, mutable=False):
    cache = _cache.get()
    if cache is None:
        return read()
    if key not in cache:
        cache[key] = read()
    # Coverage evaluation consumes its private pools; never consume a cached pool.
    return deepcopy(cache[key]) if mutable else cache[key]
