"""Read-only, document-scoped contract suggestions. Never update a master or draft."""
import json
import os
import urllib.error
import urllib.request

from django.utils import timezone

from ..shared.errors import require
from ..supplier_relations.models import SupplierSettlementDefault


class CompanyProfileUnavailable(Exception):
    def __init__(self, message, code='COMPANY_PROFILE_UNAVAILABLE'):
        super().__init__(message)
        self.code = code


def company_profile(subject_id):
    """Use Auth's controlled profile API as this app; do not impersonate another service."""
    base = os.getenv('AUTH_DIRECTORY_INTERNAL_URL', 'http://auth-backend:8000/api/internal/directory').rstrip('/')
    secret = os.getenv('AUTH_SERVICE_INTROSPECTION_SECRET', '').strip()
    if not secret:
        raise CompanyProfileUnavailable('公司资料读取尚未配置，缺失资料请核对后填写。')
    request = urllib.request.Request(base + '/company-entities/profiles/get',
        data=json.dumps({'id': str(subject_id)}).encode(), method='POST',
        headers={'Content-Type': 'application/json', 'X-Internal-Auth-Secret': secret,
                 'X-Internal-Service': 'procurement-management-backend'})
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise CompanyProfileUnavailable('采购尚未获准读取公司银行、税号等资料，相关字段暂留空。',
                                           'COMPANY_PROFILE_FORBIDDEN') from exc
        raise CompanyProfileUnavailable('公司资料暂时无法读取，可重试或核对后填写。') from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise CompanyProfileUnavailable('公司资料暂时无法读取，可重试或核对后填写。') from exc
    if not isinstance(payload, dict):
        raise CompanyProfileUnavailable('公司资料返回格式无效，未带入该资料。')
    item = payload.get('item')
    if payload.get('ok') is not True or not isinstance(item, dict) or str(item.get('id')) != str(subject_id):
        raise CompanyProfileUnavailable('公司资料来源不匹配，未带入该资料。')
    return item


def contract_prefill(ctx, order):
    ctx.require_business()
    require(order.ledger.enabled, '账套已停用，不能办理业务', code='LEDGER_DISABLED', status=409)
    eligible = (order.status in {'draft', 'returned'} and order.contract_source != 'supplier_upload'
                and not order.contract_versions.exists())
    result = {'orderId': str(order.pk), 'version': str(order.row_version),
              'ledgerId': str(order.ledger_id), 'supplierProfileId': str(order.supplier_profile_id or ''),
              'eligible': eligible, 'values': {}, 'sources': {}, 'notices': []}
    if not eligible:
        return result
    values, sources = result['values'], result['sources']

    def add(key, value, source):
        if isinstance(value, str) and value.strip():
            limit = 5000 if key in {'settlement', 'transport'} else 1000 if key in {'address', 'companyAddress'} else 255
            if len(value) > limit:
                result['notices'].append({'code': 'PREFILL_VALUE_TOO_LONG', 'message': '部分供应商资料过长，未自动带入，请核对后填写。'})
                return
            values[key] = value
            sources[key] = source

    add('date', timezone.localdate().isoformat(), 'current-date')
    # Company identity is the persisted order ledger, not a client-supplied ledger.
    add('buyerCompany', order.ledger.name, 'order-ledger')
    try:
        company = company_profile(order.ledger.subject_id)
    except CompanyProfileUnavailable as exc:
        result['notices'].append({'code': exc.code, 'message': str(exc)})
    else:
        for key, field in {'companyAddress': 'address', 'companyPhone': 'phone', 'companyFax': 'fax',
                           'address': 'address', 'buyerBank': 'bankName', 'buyerAccount': 'bankAccount',
                           'buyerTax': 'taxNumber'}.items():
            add(key, company.get(field), 'company-profile')

    names = {row.get('userId'): row.get('name') for row in ctx.employees
             if row.get('status', 'active') == 'active' and row.get('accountStatus', 'enabled') == 'enabled'}
    for key, user_id in [('contact', order.buyer_user_id), ('buyerAgent', order.buyer_user_id),
                         ('buyerApproval', order.approver_user_id)]:
        add(key, names.get(user_id), 'assigned-person')
    if not order.supplier_profile_id:
        return result
    profile, supplier = order.supplier_profile, order.supplier_profile.supplier
    for key, field in {'supplierAgent': 'contact_name', 'supplierPhone': 'contact_phone',
                       'supplierTax': 'tax_number'}.items():
        add(key, getattr(supplier, field), 'supplier-master')
    from ..supplier_relations.import_queries import profiles_for
    imported = profiles_for(ctx, supplier.pk).first()
    if imported:
        for key, field in {'supplierAgent': 'contact', 'supplierPhone': 'phone'}.items():
            if key not in values:
                add(key, getattr(imported, field), 'supplier-active-profile')
    cooperation = profile.settlement_snapshot if isinstance(profile.settlement_snapshot, dict) else {}
    for key, field in {'supplierBank': 'bankName', 'supplierAccount': 'bankAccount',
                       'supplierFax': 'fax', 'transport': 'deliveryTerms'}.items():
        add(key, cooperation.get(field), 'supplier-cooperation')
    custom = SupplierSettlementDefault.objects.filter(supplier_id=supplier.pk).first()
    if custom:
        terms = [custom.payment_method, custom.settlement_method, custom.settlement_terms]
        add('settlement', '；'.join(dict.fromkeys(value for value in terms if value)), 'supplier-default')
    if 'settlement' not in values and imported:
        terms = [imported.payment_method, imported.settlement, imported.account_period]
        add('settlement', '；'.join(dict.fromkeys(value for value in terms if value)), 'supplier-active-profile')
    if 'settlement' not in values:
        terms = [cooperation.get('paymentMethod'), cooperation.get('settlementMethod'),
                 cooperation.get('settlementTerms')]
        add('settlement', '；'.join(dict.fromkeys(value for value in terms if isinstance(value, str) and value)),
            'supplier-cooperation')
    return result
