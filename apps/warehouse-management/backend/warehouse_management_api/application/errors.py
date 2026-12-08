"""Business failures independent of the HTTP adapter."""
from contextlib import contextmanager


class DomainError(Exception):
    def __init__(self, message: str, *, code: str = "DOMAIN_ERROR", status_code: int = 400, details=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.details = details


@contextmanager
def command_context(label):
    """Add a readable document/line location without changing the error contract."""
    try:
        yield
    except DomainError as error:
        raise DomainError(f'{label}：{error.message}', code=error.code, status_code=error.status_code, details=error.details) from error
