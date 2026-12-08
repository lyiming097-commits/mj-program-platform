"""Reuse explicitly prepared read relations; command objects keep fresh queries."""


def read_rows(obj, name, query):
    attribute = f"_read_{name}"
    if hasattr(obj, attribute):
        return getattr(obj, attribute)
    return getattr(obj, "_prefetched_objects_cache", {}).get(name, query)
