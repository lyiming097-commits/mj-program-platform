from .exceptions import DomainError
from .http import _error


class ApiError(DomainError):
    """Domain failure with the existing Django API status, code and extra fields."""
    def __init__(self, message, *, status, code, **extra):
        super().__init__(message, status_code=status, code=code)
        self.extra = extra

    def response(self):
        return _error(self.message, status=self.status_code, code=self.code, **self.extra)


def domain_errors(view):
    """Translate only declared domain failures; unexpected exceptions still propagate."""
    from functools import wraps

    @wraps(view)
    def wrapped(*args, **kwargs):
        try:
            return view(*args, **kwargs)
        except ApiError as exc:
            return exc.response()
    return wrapped
