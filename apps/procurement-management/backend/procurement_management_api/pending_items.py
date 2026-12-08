"""Read-only, record-level personal inbox; business services remain authoritative."""
from contextlib import contextmanager

from django.db import connection, transaction
from django.db.models import F, Q, Value, OuterRef, Subquery, TextField
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .access.queries import context
from .access.permissions import visible_tasks, visible_purchases
from .tasks.models import IntakeReview
from .purchases.models import PurchaseOrderLine
from .reminders.permissions import visible_reminders
from .settlement.models import PaymentRequest, InputInvoice, InvoiceReview
from .settlement.services import settlement_ledgers


class Filters(serializers.Serializer):
    category = serializers.ChoiceField(choices=['all', 'approval', 'finance', 'reminder'], default='all')
    search = serializers.CharField(max_length=255, allow_blank=True, default='')
    page = serializers.IntegerField(min_value=1, default=1)
    pageSize = serializers.ChoiceField(choices=[20, 50, 100], default=20)


@contextmanager
def snapshot():
    # TestCase / a surrounding snapshot may already own the transaction.
    outer = connection.in_atomic_block
    with transaction.atomic():
        if connection.vendor == 'postgresql' and not outer:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        yield timezone.now().isoformat()


def sources(ctx):
    result = []
    if ctx.can_approve:
        reviews = IntakeReview.objects.filter(task_id=OuterRef('pk')).order_by('-round_no')
        tasks = visible_tasks(ctx).filter(ledger__enabled=True, status='pending_review', received_at__isnull=True)
        tasks = tasks.annotate(latest_review=Subquery(reviews.values('status')[:1])).filter(latest_review='pending')
        result += [('intake', 'approval', tasks, 'number', 'title', None)]
        purchases = visible_purchases(ctx).filter(ledger__enabled=True, status='pending', approver_user_id=ctx.user_id)
        line = PurchaseOrderLine.objects.filter(order_id=OuterRef('pk')).order_by('line_no', 'id')
        purchases = purchases.annotate(entry_line=Cast(Subquery(line.values('pk')[:1]), TextField()))
        result += [('contract', 'approval', purchases, 'number', 'supplier_profile__supplier__name', 'entry_line')]
        payments = PaymentRequest.objects.filter(ledger_id__in=settlement_ledgers(ctx), flow_version=3,
            status='supervisor', supervisor_user_id=ctx.user_id).exclude(requester_user_id=ctx.user_id)
        result += [('payment-approval', 'approval', payments, 'number', 'payee_name', None)]
    if ctx.can_use_finance:
        payments = PaymentRequest.objects.filter(ledger_id__in=settlement_ledgers(ctx), flow_version=3,
            status__in=['pool', 'running', 'partial'])
        result += [('payment-finance', 'finance', payments, 'number', 'payee_name', None)]
        latest = InvoiceReview.objects.filter(invoice_id=OuterRef('pk')).order_by('-reviewed_at', '-id')
        invoices = InputInvoice.objects.filter(ledger_id__in=settlement_ledgers(ctx)).annotate(
            latest_result=Subquery(latest.values('result')[:1]),
            submitted_face=Cast(Subquery(latest.values('invoice_snapshot__faceVersion')[:1]), TextField()))
        # Saving an invoice already enters pending; explicit resubmission can
        # retain draft/rejected status in existing clients.
        invoices = invoices.filter(Q(status='pending') | Q(status__in=['draft', 'rejected'],
            latest_result='submitted', submitted_face=Cast(F('face_version'), TextField())))
        result += [('invoice', 'finance', invoices, 'invoice_number', 'issuer_name', None)]
    if ctx.can_use_business:
        reminders = visible_reminders(ctx).filter(status='open', recipient_user_id=ctx.user_id)
        result += [('reminder', 'reminder', reminders, 'number', 'content', None)]
    return result


FIELDS = ('p_kind', 'p_category', 'p_id', 'p_ledger', 'p_ledger_name', 'p_number',
          'p_title', 'p_status', 'p_time', 'p_version', 'p_target')
LABELS = {'intake': '接单审批', 'contract': '采购／委外合同审批', 'payment-approval': '付款主管审批',
          'payment-finance': '财务付款', 'invoice': '发票核验', 'reminder': '催办'}
STATUSES = {'pending_review': '待接单审批', 'pending': '待审批', 'supervisor': '待主管审核',
            'pool': '待财务核对', 'running': '财务已受理', 'partial': '部分付款', 'open': '未办结'}


def read(ctx, params=None):
    counts = dict.fromkeys(['approval', 'finance', 'reminder'], 0)
    projected = []
    for kind, category, query, number, title, target in sources(ctx):
        counts[category] += query.count()
        if params is None or params['category'] not in ['all', category]:
            continue
        if params['search']:
            term = params['search']
            query = query.filter(Q(**{number+'__icontains': term}) | Q(**{title+'__icontains': term})
                                 | Q(ledger__name__icontains=term))
        text = lambda field: Coalesce(Cast(F(field), TextField()), Value('', output_field=TextField()))
        projected.append(query.order_by().annotate(
            p_kind=Value(kind), p_category=Value(category), p_id=text('pk'), p_ledger=text('ledger_id'),
            p_ledger_name=text('ledger__name'), p_number=text(number), p_title=text(title),
            p_status=text('status'), p_time=F('updated_at'), p_version=F('row_version'),
            p_target=text(target or 'pk'),
        ).values(*FIELDS))
    summary = {'total': sum(counts.values()), 'counts': counts}
    if params is None:
        return summary
    query = projected[0].union(*projected[1:], all=True).order_by('-p_time', 'p_kind', 'p_id') if projected else None
    total = query.count() if query is not None else 0
    size = params['pageSize']
    pages = max(1, (total+size-1)//size)
    page = min(params['page'], pages)
    rows = query[(page-1)*size:page*size] if query is not None else []
    items = [{
        'id': f"{r['p_kind']}:{r['p_id']}", 'kind': r['p_kind'], 'category': r['p_category'],
        'recordId': r['p_id'], 'targetId': r['p_target'], 'ledgerId': r['p_ledger'],
        'ledgerName': r['p_ledger_name'], 'number': r['p_number'], 'title': r['p_title'],
        'typeLabel': LABELS[r['p_kind']], 'status': r['p_status'],
        'statusLabel': '待核验' if r['p_kind']=='invoice' else STATUSES.get(r['p_status'], r['p_status']),
        'time': r['p_time'].isoformat(), 'version': str(r['p_version']), 'actions': {'handle': True},
    } for r in rows]
    return {'items': items, 'total': total, 'page': page, 'pageSize': size, 'totalPages': pages, 'summary': summary}


class PendingSummary(APIView):
    def get(self, request):
        ctx = context(request)
        with snapshot() as at:
            result = read(ctx)
        return Response({'ok': True, **result, 'generatedAt': at})


class PendingItems(APIView):
    def get(self, request):
        filters = Filters(data=request.query_params)
        filters.is_valid(raise_exception=True)
        ctx = context(request)
        with snapshot() as at:
            result = read(ctx, filters.validated_data)
        return Response({'ok': True, **result, 'generatedAt': at})
