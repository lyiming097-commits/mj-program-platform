"""Delete unused shared suppliers, retaining business facts and audit history."""
from django.db import IntegrityError, connection, transaction
from django.db.models import CharField, Exists, OuterRef, Q
from django.db.models.functions import Cast
from django.db.models.deletion import ProtectedError
from rest_framework import serializers as s
from rest_framework.views import APIView

from ..access.queries import context
from ..audit.services import log
from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..settlement.models import PaymentDraft, PaymentRequest
from ..shared.errors import DomainError, require
from ..shared.serializers import CommandSerializer, record
from ..shared.services import check_version
from ..shared.views import item_response, validated
from .models import SupplierSettlementDefault
from .supply_services import execute


class DeleteInput(CommandSerializer):
    operationId = s.UUIDField()


REFERENCE_LABELS = {
    "SupplierSupply": "物料供货关系", "PurchaseOrder": "采购单",
    "TaskPreparationRegistration": "备料登记", "DemandLine": "需求明细",
    "SupplierAgreement": "合作约定", "SupplierImportProfile": "导入历史",
    "PurchaseExpense": "采购辅费", "InputInvoice": "进项发票",
}


def references(supplier, profile_ids, *, exclude_directory_batch=None):
    """Inspect all FK references, including future models, across every ledger."""
    labels = set()
    for model, ids in [(Supplier, [supplier.pk]), (SupplierLedgerProfile, profile_ids)]:
        for relation in model._meta.related_objects:
            related = relation.related_model
            if model is Supplier and related in {SupplierLedgerProfile, SupplierSettlementDefault}:
                continue
            rows = related._base_manager.filter(**{relation.field.attname + "__in": ids})
            if exclude_directory_batch and related.__name__ == "SupplierDirectorySource":
                rows = rows.exclude(batch_id=exclude_directory_batch)
            if rows.exists():
                labels.add(REFERENCE_LABELS.get(related.__name__, "其他业务记录"))
    # Payment identities are historical text fields rather than foreign keys.
    identity = Q(supplier_id__iexact=str(supplier.pk)) | Q(supplier_name__iexact=supplier.name)
    for model, label in [(PaymentDraft, "付款草稿"), (PaymentRequest, "付款申请")]:
        if model.objects.filter(identity).exists():
            labels.add(label)
    return sorted(labels)


def directory_batch_references(supplier_ids, batch_id):
    profiles = SupplierLedgerProfile.objects.filter(supplier_id__in=supplier_ids).values("pk")
    for model, ids in ((Supplier, supplier_ids), (SupplierLedgerProfile, profiles)):
        for relation in model._meta.related_objects:
            related = relation.related_model
            if related is SupplierLedgerProfile:
                continue
            query = related._base_manager.filter(**{relation.field.attname + "__in": ids})
            if related.__name__ == "SupplierDirectorySource":
                query = query.exclude(batch_id=batch_id)
            if query.exists():
                return True
    suppliers = Supplier.objects.filter(pk__in=supplier_ids).annotate(id_text=Cast("pk", CharField()))
    linked = suppliers.filter(Q(id_text=OuterRef("supplier_id")) |
                              Q(name__iexact=OuterRef("supplier_name"), company_subject_id=OuterRef("ledger__subject_id")))
    return any(model.objects.filter(Exists(linked)).exists() for model in (PaymentDraft, PaymentRequest))


def preview(ctx, pk):
    ctx.require_business()
    supplier = Supplier.objects.filter(pk=pk).first()
    require(supplier is not None, "供应商不存在或已删除，请刷新列表", code="NOT_FOUND", status=404)
    profiles = list(SupplierLedgerProfile.objects.filter(supplier=supplier).values_list("pk", flat=True))
    blocked = references(supplier, profiles)
    return {"id": str(supplier.pk), "name": supplier.name, "code": supplier.code,
            "version": str(supplier.row_version), "canDelete": not blocked, "blockingReferences": blocked}


def delete_supplier(ctx, pk, data):
    def remove():
        # Match supplier creation and shared profile/settlement maintenance.
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(73621, 1)")
        supplier = Supplier.objects.select_for_update().filter(pk=pk).first()
        require(supplier is not None, "供应商不存在或已删除，请刷新列表", code="NOT_FOUND", status=404)
        check_version(supplier, data["expectedVersion"])
        profiles = list(SupplierLedgerProfile.objects.select_for_update().filter(supplier=supplier).order_by("pk"))
        defaults = list(SupplierSettlementDefault.objects.select_for_update().filter(supplier=supplier).order_by("pk"))
        blocked = references(supplier, [row.pk for row in profiles])
        require(not blocked, "供应商已有以下引用，不能删除：" + "、".join(blocked), code="SUPPLIER_REFERENCED", status=409)
        result = {"id": str(pk), "name": supplier.name, "deleted": True}
        # Catch a concurrently added FK reference; roll back settings and audit too.
        try:
            with transaction.atomic():
                log(ctx, supplier, "supplier.deleted", {"snapshot": record(supplier),
                    "profiles": [record(row) for row in profiles],
                    "settlementDefaults": [record(row) for row in defaults]}, object_type="supplier")
                SupplierSettlementDefault.objects.filter(pk__in=[row.pk for row in defaults]).delete()
                SupplierLedgerProfile.objects.filter(pk__in=[row.pk for row in profiles]).delete()
                supplier.delete()
                if connection.vendor == "postgresql":
                    with connection.cursor() as cursor:
                        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        except (ProtectedError, IntegrityError) as error:
            raise DomainError("供应商新增了业务引用，不能删除，请刷新后核对", code="SUPPLIER_REFERENCED", status=409) from error
        return result
    return execute(ctx, {**data, "kind": "supplier-delete", "supplierId": str(pk)}, remove)


class SupplierDetail(APIView):
    def get(self, request, pk):
        return item_response(preview(context(request), pk))

    def delete(self, request, pk):
        return item_response(delete_supplier(context(request), pk, validated(DeleteInput, request)))
