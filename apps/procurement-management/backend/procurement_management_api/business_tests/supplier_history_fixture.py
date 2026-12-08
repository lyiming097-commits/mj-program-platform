"""Existing-history fixtures independent of the retired upload API."""
from datetime import date
from uuid import uuid4

from ..supplier_relations.import_models import (
    SupplierImportBatch, SupplierImportProfile, SupplierImportProfileChange, SupplierImportRecord,
)
import unicodedata


def normalized(value):
    return unicodedata.normalize("NFKC", str(value or "")).strip().casefold()


class SupplierHistoryMixin:
    def historical_record(self, *, supplier_name=None, ledger=None, number="HISTORY-001",
                          amount="99.00", kind="采购订单", content="历史采购", note=""):
        ledger = ledger or self.ledger
        name = supplier_name or self.profile.supplier.name
        profile, created = SupplierImportProfile.objects.get_or_create(
            name_key=normalized(name),
            defaults={"ledger": ledger, "name": name,
                      "supplier": None if supplier_name else self.profile.supplier,
                      "contact": "历史联系人", "settlement": "月结30天",
                      "created_by_user_id": "buyer"},
        )
        batch = SupplierImportBatch.objects.create(
            ledger=ledger, file_name="existing-history.csv", file_digest=uuid4().hex * 2,
            statistics={"ready": 1, "duplicate": 0, "error": 0}, created_by_user_id="buyer",
        )
        SupplierImportProfileChange.objects.create(
            ledger=ledger, batch=batch, profile=profile, before=None if created else {},
            after={"name": name}, created_by_user_id="buyer",
        )
        return SupplierImportRecord.objects.create(
            ledger=ledger, profile=profile, batch=batch, source_line=2, kind=kind,
            record_date=date(2025, 1, 2), number=number, number_key=normalized(number),
            content=content, amount=amount, note=note, created_by_user_id="buyer",
        )
