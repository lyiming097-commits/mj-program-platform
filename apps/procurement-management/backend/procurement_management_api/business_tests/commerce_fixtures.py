"""Test-only product identities and sources, passed through real commerce intake."""
from uuid import uuid4
from django.utils import timezone
from django.db.models import Max
from ..catalogs.models import Item
from ..commerce_bridge.intake import apply_release
from ..commerce_bridge.models import CommerceSource
from ..demands.queries import demand_detail
from ..development_data.commerce import release_fixture
from ..product_sync.models import ProductSyncBinding


def bind_fixture_product(item):
    binding = ProductSyncBinding.objects.filter(item=item).first()
    if binding is None:
        source_id = (ProductSyncBinding.objects.aggregate(value=Max("pk"))["value"] or 0) + 1
        binding = ProductSyncBinding.objects.create(
            source_product_id=source_id, item=item, status="ready", observed_revision="test-r1",
            applied_revision="test-r1", observed_at=timezone.now(),
            source_snapshot={"code": item.code, "name": item.name, "unit": item.unit},
        )
    return binding


def ingest_fixture(ctx, payload, *, order_id=None):
    data = {**payload, "id": str(order_id or payload.get("id") or uuid4())}
    for line in data["lines"]:
        bind_fixture_product(Item.objects.get(pk=line["itemId"]))
    release = release_fixture(ctx, data)
    apply_release(release)
    source = CommerceSource.objects.get(source_order_id=release["sourceOrderId"])
    result = demand_detail(source.document, ctx)
    result["taskId"] = str(source.task_id)
    return {"ok": True, "item": result}


class CommerceSalesFixtures:
    def payload(self, **changes):
        return {
            "ledgerId": str(self.ledger.pk), "documentDate": "2026-11-10",
            "customerName": "销售客户", "contractNumber": "HT-COMMERCE", "projectName": "商务来源项目",
            "requesterUserId": "manager", "salesUserId": "sales",
            "lines": [{"itemId": str(self.item.pk), "itemCode": self.item.code,
                       "itemName": self.item.name, "unit": self.item.unit, "quantity": "1.000001",
                       "requestedDueDate": "2026-11-30", "customizationContent": "标准单据定制内容"}],
            **changes,
        }

    def create_source(self, payload=None, *, submission_id=None):
        return ingest_fixture(self.ctx(), payload or self.payload(), order_id=submission_id)
