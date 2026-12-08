"""Foreign-key references only; capacity, groups and processes belong to production."""
from uuid import uuid4
from ..shared.errors import require
from ..workshops.models import Workshop

NAMES = {'sheet': '钣金车间', 'wood': '木工车间', 'assembly': '装配车间', 'electronics': '电子车间'}


def receiving_name(ledger_id, code):
    """Resolve an absent reference before entering the business transaction."""
    if Workshop.objects.filter(ledger_id=ledger_id, code=code).exists():
        return None
    from ..production_bridge.transport import call
    result = call('sheet-directory', {'operationId': str(uuid4())})
    target = next((row for row in result.get('items', []) if row.get('code') == code), None)
    require(target and code in NAMES and target.get('name'), '生产端未配置接收车间，请先维护生产端目录', status=409)
    return target['name']


def reference(ledger_id, code, actor, name=None):
    require(code in NAMES, '生产端车间编码无效', status=409)
    # Do not initialize local resources, process routes or capacity settings.
    # Model defaults only satisfy historical FK constraints and are not used
    # for scheduling; production is the sole execution authority.
    return Workshop.objects.get_or_create(ledger_id=ledger_id, code=code,
        defaults={'name': name or NAMES[code], 'created_by_user_id': actor.user_id})[0]
