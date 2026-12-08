"""Called inside the existing BOM/inventory preparation transaction."""
from decimal import Decimal
from .prepurchase_models import PrePurchase
from ..shared.errors import require
from ..shared.services import touch


def legacy_quantities(disposition):
    from ..bom.supply_facts import purchase_supply
    supply = purchase_supply(disposition, disposition.bom_run_line.run.task_product_id, direct_only=True)[0]
    return supply["committed"], supply["extra"]


class RegistrationBatch:
    """Locked balances and validated purchasers for one disposition confirmation."""

    def __init__(self, ctx, dispositions, *, registering):
        from .material_policy import policy

        self.ctx = ctx
        self.policy = policy() if registering else None
        self.validated_purchasers = set()
        self.existing_dispositions = {row.pk for row in dispositions}
        self.rows = {row.disposition_id: row for row in PrePurchase.objects.select_for_update()
                     .filter(disposition_id__in=self.existing_dispositions).order_by('pk')}

    def validate_purchaser(self, user_id):
        if user_id not in self.validated_purchasers:
            self.ctx.employee(user_id, business=True)
            self.validated_purchasers.add(user_id)


def _locked_row(disposition, batch):
    if batch is not None:
        return batch.rows.get(disposition.pk)
    return PrePurchase.objects.select_for_update().filter(disposition=disposition).first()


def register(ctx, disposition, line, data, *, batch=None, effective_demand=None):
    required = data.get("requiredDate")
    require(required, "请填写预采购物料的需求日期")
    row = _locked_row(disposition, batch)
    kind = disposition.action
    require(kind in {"purchase", "outsource"}, "登记类型无效")
    # Existing dispositions carry their batch-loaded legacy allocations.
    # A disposition first created in this command cannot have a legacy order.
    has_legacy = kind == "outsource" and (batch is None or disposition.pk in batch.existing_dispositions)
    legacy_task, legacy_extra = legacy_quantities(disposition) if has_legacy else (Decimal(0), Decimal(0))
    task_quantity, extra_quantity = disposition.quantity-legacy_task, disposition.extra_stock_quantity-legacy_extra
    require(task_quantity >= 0 and extra_quantity >= 0, "登记额度不能低于历史委外数量", status=409)
    require(not row or kind == "outsource" or not (row.ordered_task_quantity or row.ordered_extra_quantity),
            "预采购已部分制单，不能从备料覆盖，请在单据制作调整剩余余额", code="PRE_PURCHASE_ORDERED", status=409)
    require(not row or (task_quantity >= row.ordered_task_quantity and extra_quantity >= row.ordered_extra_quantity), "登记额度不能低于已制单数量，请在单据制作调整未制单余额", code="PRE_PURCHASE_ORDERED", status=409)
    require(not row or row.kind == kind, "登记类型不能修改", status=409)
    require(not row or not (row.ordered_task_quantity or row.ordered_extra_quantity) or row.required_date == required, "已制单来源的需求日期不可修改", status=409)
    snapshot = {key: getattr(line, key) for key in ("item_code", "item_name", "model", "brand", "unit")}
    from .material_policy import assign, policy
    requested = data.get('purchaserUserId', '')
    active = row is not None and row.status == 'active'
    registrant = row.handler_user_id if active else ctx.user_id
    rules = batch.policy if batch is not None else policy()
    restricted = str(line.item_id) in rules[0]
    if not restricted:
        require(not requested or requested == (row.purchaser_user_id if active else registrant),
            '未配置固定规则的物料沿用登记人负责；换人请显式移交余额', code='MATERIAL_TRANSFER_REQUIRED', status=409)
        requested = row.purchaser_user_id if active else registrant
    purchaser, assignment = assign(ctx, line.item_id, registrant, requested,
                                  expected_version=data.get('materialRuleVersion'), policy_snapshot=rules,
                                  validate_purchaser=batch.validate_purchaser if batch is not None else None)
    require(not active or purchaser == row.purchaser_user_id,
        '已登记余额的采购负责人不能通过重复登记更换，请先移交未制单余额', code='MATERIAL_TRANSFER_REQUIRED', status=409)
    before = row.purchasing_assignment_snapshot if row else None
    if active:
        assignment = {**(before or {}), **assignment, 'source': (before or {}).get('source') or assignment['source']}
    assignment['operatorUserId'] = ctx.user_id
    values = dict(kind=kind, purchaser_user_id=purchaser, purchasing_assignment_snapshot=assignment,
        task_id=line.run.task_product.task_id, task_product_id=line.run.task_product_id, item_id=line.item_id,
        split_key=line.run.split_key, source_key=disposition.source_key,
        source_path=line.source_level_path, source_signature=line.run.source_signature,
        item_snapshot=snapshot, task_quantity=task_quantity,
        extra_quantity=extra_quantity, required_date=required,
        handler_user_id=registrant, status="active")
    values['bom_verification'] = ({'registeredEffectiveDemand': str(effective_demand)}
        if effective_demand is not None else {})
    if row:
        for key, value in values.items():
            setattr(row, key, value)
        touch(row, ctx)
    else:
        row = PrePurchase.objects.create(ledger_id=line.ledger_id, disposition=disposition,
            created_by_user_id=ctx.user_id, **values)
    if batch is not None:
        batch.rows[disposition.pk] = row
        row.disposition = disposition
    from ..audit.services import log
    log(ctx, row, 'pre_purchase_register_assignment', {'before':before, 'after':assignment})
    return row


def guard_disposition(disposition, *, replacing=False, batch=None):
    row = _locked_row(disposition, batch)
    kind = disposition.action
    require(kind in {"purchase", "outsource"}, "登记类型无效")
    legacy_task, legacy_extra = legacy_quantities(disposition) if kind == "outsource" else (Decimal(0), Decimal(0))
    task_quantity, extra_quantity = disposition.quantity-legacy_task, disposition.extra_stock_quantity-legacy_extra
    require(task_quantity >= 0 and extra_quantity >= 0, "登记额度不能低于历史委外数量", status=409)
    require(not row or kind == "outsource" or not (row.ordered_task_quantity or row.ordered_extra_quantity),
        "该 BOM 来源已制采购单，不能从备料覆盖或改用其他分流", code="PRE_PURCHASE_ORDERED", status=409)
    if row and replacing:
        row.status = "cancelled"
        row.task_quantity, row.extra_quantity = 0, 0
        row.row_version += 1
        row.save(update_fields=["status", "task_quantity", "extra_quantity", "row_version", "updated_at"])
