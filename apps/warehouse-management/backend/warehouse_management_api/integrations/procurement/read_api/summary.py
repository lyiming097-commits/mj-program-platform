import json
from datetime import timedelta

from django.core import signing
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from ....application.contracts import signature
from ....application.errors import DomainError
from ..models import ProcurementInventorySnapshot
from .auth import authorize
from .summary_projection import project
from .snapshot_pages import store_rows, read_page


class InventorySummary(APIView):
    authentication_classes = []
    permission_classes = []

    def get(self, request):
        return self.read(request, request.query_params, maximum=200, encoded=True)

    def post(self, request):
        # Service-authenticated read, never a business mutation. The complete
        # normalized filter remains bound to one immutable paginated snapshot.
        return self.read(request, request.data, maximum=5000, encoded=False)

    def read(self, request, params, *, maximum, encoded):
        authorize(request)
        try:
            if not isinstance(params, dict) and not encoded:
                raise ValueError()
            if set(params) - {'materialCodes', 'limit', 'cursor'}:
                raise ValueError()
            codes = json.loads(params.get('materialCodes', '[]')) if encoded else params.get('materialCodes', [])
            if not encoded and not codes:
                raise ValueError()
            if not isinstance(codes, list) or len(codes) > maximum or any(not isinstance(v, str) or not v or len(v) > 128 for v in codes):
                raise ValueError()
            codes = sorted(set(codes))
            limit = int(params.get('limit', 200))
            if not 1 <= limit <= 500:
                raise ValueError()
            cursor = params.get('cursor')
            if not cursor:
                # Expiry maintenance must not compete inside the stock's
                # REPEATABLE READ transaction with another snapshot reader.
                ProcurementInventorySnapshot.objects.filter(created_at__lt=timezone.now()-timedelta(minutes=10)).delete()
            nested = connection.in_atomic_block
            with transaction.atomic():
                if connection.vendor == 'postgresql' and not nested:
                    with connection.cursor() as sql:
                        sql.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                if cursor:
                    page = signing.loads(cursor, salt='procurement-global-stock-v1', max_age=600)
                    snapshot = ProcurementInventorySnapshot.objects.filter(pk=page['snapshot'], filters=codes,
                        created_at__gte=timezone.now()-timedelta(minutes=10)).first()
                    if not snapshot:
                        raise DomainError('库存分页快照已失效，请重新读取', code='SNAPSHOT_EXPIRED', status_code=409)
                    offset = page['offset']
                else:
                    scope, items, companies = project(codes)
                    snapshot = ProcurementInventorySnapshot.objects.create(scope_signature=scope,
                        content_signature=signature({'items': items, 'companies': companies}),
                        row_count=len(items), companies=companies, filters=codes)
                    store_rows(snapshot, items)
                    offset = 0
                rows, more = read_page(snapshot, offset, limit)
                next_offset = offset + len(rows)
                token = signing.dumps({'snapshot': str(snapshot.pk), 'offset': next_offset}, salt='procurement-global-stock-v1') if more else None
                return Response({'ok': True, 'scope': 'all-companies', 'scopeSignature': snapshot.scope_signature,
                    'contentSignature': snapshot.content_signature, 'snapshotId': str(snapshot.pk),
                    'asOf': snapshot.created_at.isoformat(), 'nextCursor': token,
                    'companies': snapshot.companies, 'items': rows})
        except (ValueError, TypeError, KeyError, signing.BadSignature) as exc:
            raise DomainError('库存查询参数或分页游标无效', code='INVALID_QUERY') from exc
