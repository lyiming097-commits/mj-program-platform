"""Company subject IDs belong to Auth. The numbering regions belong to procurement."""
from django.db import connection
from django.db.models import F, Q, QuerySet, Subquery

from ..catalogs.models import Ledger, Supplier, SupplierLedgerProfile
from ..models import AppConfigurationRevision
from ..shared.errors import require
from .directory_models import SupplierRegion

DIRECTORY_KEY = "supplier-company-directory"
PENDING = "00.00"


def enabled():
    return AppConfigurationRevision.objects.filter(key=DIRECTORY_KEY).exists()


def lock_directory():
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(73621, 1)")


def directory_changed():
    AppConfigurationRevision.objects.filter(key=DIRECTORY_KEY).update(revision=F("revision") + 1)


def supplier_search(term):
    return (Q(code__icontains=term) | Q(name__icontains=term)
            | Q(directory_sources__original_code__iexact=term))


def eligible_suppliers(ledgers, *, enabled_only=True):
    rows = Supplier.objects.all()
    if not enabled():
        return rows
    if isinstance(ledgers, QuerySet):
        ledgers = ledgers.values("pk")
    subject_ids = Ledger.objects.filter(pk__in=ledgers, enabled=True).exclude(subject_id="")
    rows = rows.filter(company_subject_id__in=Subquery(subject_ids.values("subject_id")))
    return rows.filter(directory_disabled=False) if enabled_only else rows


def eligible_profiles(ledger_id):
    return SupplierLedgerProfile.objects.filter(supplier__in=eligible_suppliers([ledger_id]))


def require_company(supplier, ledger_id):
    if not enabled():
        return
    require(not supplier.directory_disabled, "供应商已停用", code="SUPPLIER_INACTIVE", status=409)
    require(supplier.company_subject_id and Ledger.objects.filter(pk=ledger_id, enabled=True,
            subject_id=supplier.company_subject_id).exists(), "该供应商不属于当前采购公司的供应商目录",
            code="SUPPLIER_COMPANY_MISMATCH", status=409)


def next_code(prefix):
    """Allocate inside the same transaction as supplier creation, without recycling codes."""
    region = SupplierRegion.objects.select_for_update().filter(pk=prefix).first()
    require(region is not None, "请选择有效的供应商编码地区", code="SUPPLIER_REGION_INVALID")
    region.last_sequence += 1
    region.save(update_fields=["last_sequence"])
    return f"{region.prefix}.{region.last_sequence:03d}"


def code_correction(supplier, original_code):
    if not supplier.region_prefix or not original_code or original_code == supplier.code:
        return None
    return {"supplierId": str(supplier.pk), "originalCode": original_code, "currentCode": supplier.code}
