from ..shared.errors import require
from ..shared.services import check_version, find, touch
from ..shared.serializers import record
from ..warehouse.models import WarehouseFeedback
from ..audit.services import log
from .models import WarehouseCollaboration
from .task_services import require_execution, invalidate


def publication_item(task):
    from ..catalogs.models import Item
    require(task.item_code.strip(), "生产物料缺少有效金蝶编码，无法办理仓储入库", code="WAREHOUSE_ITEM_CODE_REQUIRED", status=409)
    item = Item.objects.filter(code=task.item_code, unit=task.unit, enabled=True).first()
    require(item is not None, '生产物料未匹配有效采购档案，请先补齐编码和单位', code='SOURCE_ITEM_REQUIRED', status=409)
    return item


def prepare_publication(ctx, task):
    ctx.require_business()
    require(not task.successors.exists(), '中间车间请交接至后车间，由末车间办理入库', status=409)
    publication_item(task)
    from ..warehouse_sync.reservations.bindings import read_binding
    binding = read_binding(task.ledger_id)
    item = publication_item(task)
    material = binding['materials'].get(str(item.pk))
    require(material and material['unit'] == item.unit, '生产物料缺少仓储绑定或单位不一致，请先核对物料档案', code='WAREHOUSE_MATERIAL_UNBOUND', status=409)
    return binding


def request_receipt(ctx, task, data, *, binding=None):
    require_execution(ctx, task)
    check_version(task, data["expectedVersion"])
    require(not task.successors.exists(), "前车间任务请交接至后车间，由末车间申请入库")
    previous = task.warehouse_requests.first()
    if previous:
        if not previous.company_id or not previous.source_snapshot:
            require(not previous.receipt_id, '历史协同请求已关联入库回执，请先核对原仓储单据，避免重复下推', status=409)
            require(binding and str(binding['ledgerId']) == str(task.ledger_id), '缺少有效仓储公司绑定', status=409)
            item = publication_item(task)
            if task.assembly_line_id:
                from .production_publications import require_assembly_quota
                require_assembly_quota(task)
            previous.company_id = str(binding['companyId'])
            previous.source_snapshot = {'itemId':str(item.pk), 'code':item.code, 'name':item.name, 'unit':item.unit, 'specification':item.model}
            touch(previous, ctx)
            invalidate(ctx, task)
        return record(previous)
    return publish_receipt(ctx, task, binding=binding)


def publish_receipt(ctx, task, *, binding, receipt_basis='workshop_handoff'):
    require(task.issued_at and task.status != 'cancelled', '任务尚未有效下达', status=409)
    require(not task.successors.exists(), '中间车间不能发布生产入库来源', status=409)
    require(binding and str(binding['ledgerId']) == str(task.ledger_id), '缺少有效仓储公司绑定', status=409)
    item = publication_item(task)
    if receipt_basis == 'assembly_issued':
        material = binding.get('materials', {}).get(str(item.pk))
        require(task.assembly_line_id and material and material['unit'] == item.unit,
                '装配产品缺少仓储绑定或单位不一致，请先核对物料档案', code='WAREHOUSE_MATERIAL_UNBOUND', status=409)
    if task.assembly_line_id:
        from .production_publications import require_assembly_quota
        require_assembly_quota(task)
    request = WarehouseCollaboration.objects.create(task=task, kind='production_receipt' if task.production_line_id else 'finished_receipt',
        ledger_id=task.ledger_id, quantity=task.quantity, company_id=str(binding['companyId']), receipt_basis=receipt_basis,
        source_snapshot={'itemId':str(item.pk), 'code':item.code, 'name':item.name, 'unit':item.unit, 'specification':item.model},
        created_by_user_id=ctx.user_id)
    touch(task, ctx)
    invalidate(ctx, task)
    log(ctx, request, "request_receipt")
    return record(request)


def attach_receipt(ctx, request, data):
    ctx.require_business()
    require_execution(ctx, request.task)
    check_version(request, data["expectedVersion"])
    feedback = find(WarehouseFeedback, data["receiptId"], ledger_id=request.ledger_id)
    require(request.task.production_line_id and feedback.production_line_id == request.task.production_line_id, "回执不属于当前生产来源行")
    require(feedback.is_current and feedback.source_app == "warehouse-management" and feedback.kind == "production_receipt", "只接受仓库当前有效的生产入库回执")
    require(feedback.qualified_quantity <= request.quantity, "回执合格量超过协同请求数量")
    request.receipt = feedback
    request.status = "received" if feedback.qualified_quantity >= request.quantity else "partial_receipt"
    touch(request, ctx)
    invalidate(ctx, request.task)
    log(ctx, request, "attach_receipt")
    return record(request)
