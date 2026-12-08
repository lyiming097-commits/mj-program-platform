import hashlib
import json
import uuid
from .errors import require
from .serializers import wire


def signature(value):
    return hashlib.sha256(
        json.dumps(
            wire(value), sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
    ).hexdigest()


def number(prefix):
    return f"{prefix}-{uuid.uuid4().hex.upper()}"


def check_version(obj, expected):
    require(
        str(obj.row_version) == str(expected),
        "数据已更新，请重新加载后核对",
        code="VERSION_CONFLICT",
        status=409,
    )


def touch(obj, ctx):
    obj.row_version += 1
    obj.updated_by_user_id = ctx.user_id
    obj.save()


def get_locked(query, pk, expected):
    require(
        query.filter(pk=pk).exists(),
        "对象不存在或无权访问",
        code="NOT_FOUND",
        status=404,
    )
    obj = query.model.objects.select_for_update(no_key=True).filter(pk=pk).first()
    require(obj is not None, "对象不存在或无权访问", code="NOT_FOUND", status=404)
    check_version(obj, expected)
    return obj


def same_ledger(obj, ledger_id):
    require(
        str(obj.ledger_id) == str(ledger_id), "不允许跨账套引用", code="CROSS_LEDGER"
    )


def find(model, pk, *, ledger_id=None):
    obj = model.objects.filter(pk=pk).first()
    require(obj is not None, "引用对象不存在", code="NOT_FOUND", status=404)
    if ledger_id is not None:
        same_ledger(obj, ledger_id)
    return obj


def line_total(quantity, price, *, maximum="999999999999999999.999999"):
    from decimal import Decimal, localcontext, ROUND_HALF_UP

    with localcontext() as ctx:
        ctx.prec = 64
        result = (quantity * price).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    require(result <= Decimal(maximum), "明细金额超过存储或合同上限")
    return result
