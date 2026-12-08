"""No live upstream or warehouse connection is enabled in the initialization release."""
from .shared.errors import DomainError


def unavailable(*_args, **_kwargs):
    raise DomainError('任务源或仓储适配尚未接通，本次未提交',
                      code='INTEGRATION_NOT_CONFIGURED', status=409)
