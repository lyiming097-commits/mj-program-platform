from .access.queries import context


def _access(request, write=False):
    ctx = context(request)
    return ctx, None
