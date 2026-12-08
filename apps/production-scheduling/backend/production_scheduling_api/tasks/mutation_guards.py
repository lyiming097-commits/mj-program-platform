from ..shared.errors import require


def require_mutable(*, task):
    require(task.ledger.enabled and task.status not in {'archived', 'cancelled'},
            '来源已归档、作废或工作区不可用', code='EXECUTION_LOCKED', status=409)
