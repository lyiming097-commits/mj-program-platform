from django.db import transaction

from ...companies.scope import validate_payload_company
from ..workflow import workflow_actions, workflow_disabled_reason
from ...source_documents.models import ProductionTask, SalesRequest, SalesDeliveryPush
from ..common import get_object, check_version
from ..contracts import command_key, assert_version
from ..errors import DomainError
from .catalog import MAX_DOCUMENTS, MAX_LINES, check_stage, document_spec, record_kind
from .handlers import HANDLERS
from .journal import fingerprint, lock_tokens, previous, stamp
from .stock import validate_stock


def batch_rows(payload, stage):
    check_stage(payload.get('type'), stage)
    rows = payload.get('items')
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_DOCUMENTS or any(not isinstance(row, dict) for row in rows):
        raise DomainError('每批需要 1–200 张单据', code='INVALID_BATCH_SIZE')
    keys = [command_key(payload.get('key'))] + [command_key(row.get('key')) for row in rows]
    if len(set(keys)) != len(keys):
        raise DomainError('批次与各单据必须使用独立操作令牌', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
    identities = []
    count = 0
    for row in rows:
        if row.get('companyId') not in (None, payload.get('companyId')):
            raise DomainError('同批单据必须属于当前公司', code='COMPANY_MISMATCH')
        if not isinstance(row.get('lines', []), list):
            raise DomainError('单据明细必须为列表', code='INVALID_LINES')
        count += len(row.get('lines', []))
        if stage == 'create':
            if row.get('id') or not isinstance(row.get('clientKey'), str) or not row['clientKey'].strip():
                raise DomainError('新建单据需要独立分组标识，不能携带已有单据 ID', code='INVALID_BATCH_ITEM')
            identities.append(row['clientKey'])
        else:
            try:
                ident = int(row.get('id'))
                if not 0 < ident < 2**63:
                    raise ValueError()
            except (TypeError, ValueError, OverflowError):
                raise DomainError('需要有效的业务单据 ID', code='INVALID_ID') from None
            identities.append(ident)
            if not row.get('version'):
                raise DomainError('每张单据都需要当前版本', code='VERSION_REQUIRED')
    if len(identities) != len(set(identities)):
        raise DomainError('同批单据或分组不能重复', code='INVALID_BATCH_ITEM')
    if count > MAX_LINES:
        raise DomainError('每批明细合计不能超过 2000 行', code='INVALID_BATCH_SIZE')
    return rows, keys


def lock_documents(kind, stage, rows, company_id):
    model = document_spec(kind)[0]
    documents = [None] * len(rows)
    if stage == 'create':
        if kind == 'production':
            tasks = []
            for index, row in enumerate(rows):
                try:
                    task = get_object(ProductionTask, row.get('taskId'))
                    validate_payload_company({'companyId': company_id}, task, required=True)
                    tasks.append((row, task))
                except DomainError as error:
                    raise located_error(error, index, row, kind) from error
            for row, initial in sorted(tasks, key=lambda pair: pair[1].pk):
                try:
                    task = get_object(ProductionTask, initial.pk, lock=True)
                    validate_payload_company({'companyId': company_id}, task, required=True)
                    if not row.get('version'):
                        raise DomainError('新建领料草稿需要生产任务版本', code='VERSION_REQUIRED')
                    check_version(task, row['version'])
                except DomainError as error:
                    raise located_error(error, rows.index(row), row, kind) from error
        return documents
    initial = {}
    for index, row in enumerate(rows):
        try:
            doc = get_object(model, row['id'])
            validate_payload_company({'companyId': company_id}, doc, required=True)
            if kind == 'transfer':
                from ...operations.transfer_scope import transfer_scope
                transfer_scope(doc, company_id, stage)
            initial[str(row['id'])] = doc
        except DomainError as error:
            raise located_error(error, index, row, kind) from error
    if kind == 'production':
        for ident in sorted({doc.production_task_id for doc in initial.values()}):
            get_object(ProductionTask, ident, lock=True)
    if kind == 'sales':
        for ident in sorted({doc.sales_request_id for doc in initial.values() if doc.sales_request_id}):
            get_object(SalesRequest, ident, lock=True)
        for ident in sorted({doc.sales_delivery_push_id for doc in initial.values() if doc.sales_delivery_push_id}):
            get_object(SalesDeliveryPush, ident, lock=True)
    for index, row in sorted(enumerate(rows), key=lambda item: int(item[1]['id'])):
        try:
            doc = get_object(model, row['id'], lock=True)
            validate_payload_company({'companyId': company_id}, doc, required=True)
            correct_type = (kind not in ('sales', 'other') or
                            (kind == 'sales' and bool(doc.sales_delivery_push_id)) or
                            (kind == 'other' and doc.outbound_type == '其他出库' and not any((
                                doc.sales_request_id, doc.production_task_id, doc.transfer_order_id, doc.outsourced_receipt_id))))
            if not correct_type:
                raise DomainError('本批混入其他出库类型的单据', code='BATCH_TYPE_MISMATCH')
            if kind == 'production':
                assert_version(str(doc.revision), str(row['version']))
            else:
                check_version(doc, row['version'])
            if stage not in workflow_actions(doc):
                raise DomainError(workflow_disabled_reason(doc) or f'{getattr(doc, "document_no", getattr(doc, "requisition_no", ""))} 当前状态不支持本批操作', code='INVALID_STATE', status_code=409)
        except DomainError as error:
            raise located_error(error, index, row, kind) from error
        documents[index] = doc
    if sum(max(len(row.get('lines', [])), doc.lines.count()) for row, doc in zip(rows, documents)) > MAX_LINES:
        raise DomainError('所选单据实际明细合计不能超过 2000 行', code='INVALID_BATCH_SIZE')
    return documents


def located_error(error, index, row, kind):
    located = DomainError(f'第 {index + 1} 单：{error.message}', code=error.code, status_code=error.status_code)
    located.details = {'index': index, 'id': row.get('id'), 'clientKey': row.get('clientKey'),
                       'recordType': record_kind(kind), **(getattr(error, 'details', None) or {})}
    return located


@transaction.atomic
def process_batch(stage, payload, *, actor):
    payload = {**payload, 'stage': stage}
    rows, keys = batch_rows(payload, stage)
    lock_tokens(keys)
    if payload['type'] == 'transfer':
        from ...operations.models import TransferOrder
        from ...master_data.models import Warehouse
        from ...operations.transfer_scope import lock_companies
        company_ids = {int(payload['companyId'])} if str(payload.get('companyId', '')).isdigit() else set()
        if stage == 'create':
            warehouse_ids = [int(row[field]) for row in rows for field in ('fromWarehouseId', 'toWarehouseId')
                             if str(row.get(field, '')).isdigit() and 0 < int(row[field]) < 2**63]
            company_ids.update(Warehouse.objects.filter(pk__in=warehouse_ids).values_list('company_id', flat=True))
        else:
            for source, target in TransferOrder.objects.filter(pk__in=[row['id'] for row in rows]).values_list('company_id', 'to_warehouse__company_id'):
                company_ids.update((source, target))
        lock_companies(company_ids)
    validate_payload_company(payload, required=True)
    kind = payload['type']
    _, event_model, relation = document_spec(kind)
    digest = fingerprint(payload, actor)
    receipt = previous(keys[0], digest, 'ob_batch_' + stage, event_model)
    replays = [previous(key, fingerprint(payload, actor, item=row), 'ob_item_' + stage, event_model)
               for row, key in zip(rows, keys[1:])]
    if receipt:
        if not all(replays):
            raise DomainError('批次回执不完整，请联系管理员核对', code='BATCH_RECEIPT_INCOMPLETE', status_code=409)
        return replays
    if any(replays):
        raise DomainError('单据令牌已用于其他批次', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
    documents = lock_documents(kind, stage, rows, payload['companyId'])
    validate_stock(kind, stage, rows, documents, payload['companyId'])
    results = []
    for index, (row, doc) in enumerate(zip(rows, documents)):
        body = {key: value for key, value in row.items() if key != 'clientKey'}
        body['companyId'] = payload['companyId']
        body['zeroCostConfirmed'] = payload.get('zeroCostConfirmed', False)
        try:
            result = HANDLERS[kind](stage, body, doc, actor=actor)
        except DomainError as error:
            raise located_error(error, index, row, kind) from error
        stamp(result, event_model, relation, keys[index + 1], fingerprint(payload, actor, item=row), stage, actor)
        results.append(result)
    stamp(results[0], event_model, relation, keys[0], digest, stage, actor, batch=True, count=len(results))
    return results
