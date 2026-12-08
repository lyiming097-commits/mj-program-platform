"""Exact six-place money. Quantities, rates and historical snapshots are separate."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from functools import wraps

SCALE = 6
FACTOR = 10 ** SCALE
QUANTUM = Decimal('0.000001')


def money(value=0):
    with localcontext() as ctx:
        ctx.prec = 64
        return Decimal(str(value or 0)).quantize(QUANTUM, rounding=ROUND_HALF_UP)


def text(value=0):
    return format(money(value), '.6f')


def allocate(total, weights):
    """Largest remainder in millionths; input order is the stable tie breaker."""
    total = money(total)
    weights = [(key, Decimal(str(value))) for key, value in weights]
    if total < 0 or not weights or any(not v.is_finite() or v < 0 for _, v in weights):
        raise ValueError('分配金额或基数无效')
    places = max(0, *(-v.as_tuple().exponent for _, v in weights))
    with localcontext() as ctx:
        ctx.prec = 64
        units = int(total * FACTOR)
        integers = [(key, int(v * (10 ** places))) for key, v in weights]
    denominator = sum(v for _, v in integers)
    if denominator <= 0:
        raise ValueError('缺少有效分配基数')
    shares = [divmod(units * v, denominator) for _, v in integers]
    remaining = units - sum(q for q, _ in shares)
    order = sorted(range(len(shares)), key=lambda i: (-shares[i][1], i))
    extras = set(order[:remaining])
    with localcontext() as ctx:
        ctx.prec = 64
        return {key: Decimal(shares[i][0] + (i in extras)).scaleb(-SCALE)
                for i, (key, _) in enumerate(integers)}


def precise(callback):
    @wraps(callback)
    def run(*args, **kwargs):
        with localcontext() as ctx:
            ctx.prec = 64
            ctx.rounding = ROUND_HALF_UP
            return callback(*args, **kwargs)
    return run
