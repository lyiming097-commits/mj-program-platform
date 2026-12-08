"""Kitting depends on an explicit source fact; missing facts fail closed."""
from decimal import Decimal


def ready_quantity(target):
    facts = target.source_snapshot.get('kit', {})
    if facts.get('sourceSignature') != target.task_product.source_signature:
        return Decimal(0), ['齐料依据尚未接入或来源已变化']
    try:
        ready = Decimal(str(facts['readyQuantity']))
        if not ready.is_finite() or ready < 0 or ready.as_tuple().exponent < -6:
            raise ValueError
    except (KeyError, ValueError, ArithmeticError):
        return Decimal(0), ['齐料数量无效，请重新核对来源事实']
    ready = min(ready, target.required_quantity)
    return ready, [] if ready >= target.required_quantity else ['装配部件尚未齐备']
