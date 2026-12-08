from datetime import timedelta
from uuid import UUID

from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from ....application.contracts import signature
from ....application.errors import DomainError
from ....master_data.models import Warehouse
from ..models import ProcurementConnection, ProcurementReadFact, ProcurementReadSnapshot
from .auth import authorize
from . import projections
from .scope import scope_signature
from .snapshot_pages import store_rows, read_page, offset_after

RESOURCES = {'bindings', 'inventory', 'receipts', 'issues', 'returns'}


def versioned(connection, resource, key, payload):
    digest = signature(payload)
    current = ProcurementReadFact.objects.filter(connection=connection, resource=resource, source_key=key).first()
    if not current or current.content_signature != digest:
        revision = current.revision + 1 if current else 1
        payload = {**payload, 'asOf': timezone.now().isoformat()}
        current, _ = ProcurementReadFact.objects.update_or_create(connection=connection, resource=resource,
            source_key=key, defaults={'revision': revision, 'content_signature': digest, 'payload': payload})
    return {'kind': {'receipts': 'receipt', 'issues': 'issue', 'returns': 'return', 'inventory': 'inventory', 'bindings': 'binding'}[resource],
            'key': key, 'revision': current.revision, 'payload': current.payload}


def versioned_rows(connection, resource, values):
    """The caller holds the connection lock; version the whole export in batches."""
    current = {row.source_key: row for row in ProcurementReadFact.objects.filter(connection=connection, resource=resource)}
    created, changed, result = [], [], []
    kind = {'receipts': 'receipt', 'issues': 'issue', 'returns': 'return', 'inventory': 'inventory', 'bindings': 'binding'}[resource]
    for value in values:
        if isinstance(value, dict):
            result.append(value)
            continue
        key, payload = value
        digest = signature(payload)
        row = current.get(key)
        if row is None:
            row = ProcurementReadFact(connection=connection, resource=resource, source_key=key,
                revision=1, content_signature=digest, payload={**payload, 'asOf': timezone.now().isoformat()})
            current[key] = row
            created.append(row)
        elif row.content_signature != digest:
            row.revision += 1
            row.content_signature = digest
            row.payload = {**payload, 'asOf': timezone.now().isoformat()}
            changed.append(row)
        result.append({'kind': kind, 'key': key, 'revision': row.revision, 'payload': row.payload})
    ProcurementReadFact.objects.bulk_create(created, batch_size=500)
    ProcurementReadFact.objects.bulk_update(changed, ['revision', 'content_signature', 'payload'], batch_size=500)
    return result


class ReadFeed(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request, resource):
        authorize(request)
        try:
            ledger_id = UUID(request.query_params.get('ledgerId', ''))
            limit = int(request.query_params.get('limit', 200))
            if resource not in RESOURCES or not 1 <= limit <= 500:
                raise ValueError()
            cursor = request.query_params.get('cursor')
            allowed_filters = {'materialId', 'warehouseId'} if resource == 'inventory' else {'sourceLineId', 'sourceDocumentId'} if resource in ('receipts', 'issues', 'returns') else set()
            if set(request.query_params) - {'ledgerId', 'limit', 'cursor'} - allowed_filters:
                raise ValueError()
            filters = {name: request.query_params[name] for name in allowed_filters if request.query_params.get(name)}
            with transaction.atomic():
                connection = ProcurementConnection.objects.select_for_update(no_key=True).select_related('company').filter(
                    ledger_id=ledger_id, enabled=True, company__status='启用').first()
                if not connection:
                    raise DomainError('未找到有效账套与公司绑定', code='BINDING_REQUIRED', status_code=409)
                warehouses = list(Warehouse.objects.filter(company=connection.company, pk__in=connection.warehouse_ids, status='在用').order_by('pk'))
                if not warehouses or {str(x.pk) for x in warehouses} != {str(x) for x in connection.warehouse_ids}:
                    raise DomainError('允许仓库为空、停用或不属于绑定公司', code='WAREHOUSE_SCOPE_INVALID', status_code=409)
                scope = scope_signature(connection, warehouses)
                if 'warehouseId' in filters and filters['warehouseId'] not in {str(x.pk) for x in warehouses}:
                    raise DomainError('查询仓库超出允许范围', code='WAREHOUSE_SCOPE_INVALID', status_code=403)
                if cursor:
                    page = signing.loads(cursor, salt='procurement-read-v1', max_age=600)
                    if page.get('filters', {}) != filters:
                        raise ValueError()
                    snapshot = ProcurementReadSnapshot.objects.filter(pk=page['snapshot'], connection=connection,
                        resource=resource, scope_signature=scope, created_at__gte=timezone.now()-timedelta(minutes=10)).first()
                    if not snapshot:
                        raise DomainError('读取快照已失效，请重新核对全部分页', code='SNAPSHOT_EXPIRED', status_code=409)
                    after = page['after']
                else:
                    rows = []
                    for row in versioned_rows(connection, resource, getattr(projections, resource)(connection, warehouses)):
                        identity = row.get('source', row['payload'])
                        if all(str(identity.get(key, '')) == expected for key, expected in filters.items()):
                            rows.append(row)
                    rows.sort(key=lambda x: x['key'])
                    snapshot = ProcurementReadSnapshot.objects.create(connection=connection, resource=resource,
                        scope_signature=scope, row_count=len(rows))
                    store_rows(snapshot, rows)
                    ProcurementReadSnapshot.objects.filter(created_at__lt=timezone.now()-timedelta(minutes=10)).delete()
                    after = None
                rows, more = read_page(snapshot, offset_after(snapshot, after), limit)
                next_cursor = signing.dumps({'snapshot': str(snapshot.pk), 'after': rows[-1]['key'], 'filters': filters}, salt='procurement-read-v1') if more else None
                return Response({'ok': True, 'items': rows, 'nextCursor': next_cursor, 'scopeSignature': scope,
                    'snapshotId': str(snapshot.pk), 'asOf': snapshot.created_at.isoformat()})
        except (ValueError, TypeError, KeyError, signing.BadSignature) as exc:
            raise DomainError('账套、分页参数或游标无效', code='INVALID_QUERY') from exc
