import re
from collections import Counter, defaultdict
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID, uuid5

from django.core.management.base import CommandError
from django.utils import timezone

NAMESPACE = UUID("493aa11a-d42b-5c2c-8c74-b9be09475c70")
SOURCE = "procurement-prototype-v2.3"
ACTOR = "prototype-seed:v2.3"


def identity(kind, key):
    return uuid5(NAMESPACE, f"{kind}:{key}")


def person(name):
    return f"prototype:{identity('person', name).hex}" if name else ""


def decimal(value):
    if value is None or value == "":
        return Decimal(0)
    return Decimal(str(value))


def day(value):
    match = re.match(r"\d{4}-\d{2}-\d{2}", str(value or ""))
    return date.fromisoformat(match[0]) if match else None


def instant(value):
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return timezone.make_aware(result) if timezone.is_naive(result) else result


def supply(value):
    value = str(value or "")
    if value in ("make",) or re.search("自制|内产", value):
        return "make"
    if value == "outsource" or "委外" in value:
        return "outsource"
    return "buy"


class Seed:
    def __init__(self, fixture):
        self.fixture = fixture
        self.reference = day(fixture["source"]["referenceDate"])
        self.as_of = timezone.make_aware(datetime.combine(self.reference, time(12)))
        self.counts = Counter()
        self.ids = defaultdict(list)
        self.ledgers = {}
        self.items = {}
        self.series = {}
        self.suppliers = {}

    def create(self, model_class, key, **fields):
        pk = identity(model_class._meta.model_name, key)
        if model_class.objects.filter(pk=pk).exists():
            raise CommandError(f"发现未完成或冲突的原型记录：{model_class.__name__}/{key}；未覆盖数据。")
        obj = model_class(id=pk, created_by_user_id=ACTOR, **fields)
        # Validate precision/length before PostgreSQL can silently round imported values.
        for field in model_class._meta.concrete_fields:
            if field.primary_key or field.is_relation or field.auto_created or field.name in ("created_at", "updated_at"):
                continue
            field.run_validators(field.to_python(getattr(obj, field.attname)))
        obj.save(force_insert=True)
        self.counts[model_class._meta.model_name] += 1
        self.ids[model_class._meta.model_name].append(str(pk))
        return obj

    def ledger(self, key):
        return self.ledgers[{"bn": "baonuo"}.get(key, key or "mj")]

    def item(self, row, *, kind="material", series=None, product=None):
        from ..catalogs.models import Item

        code = row.get("code") or row.get("productCode") or ""
        if not code:
            return None  # Uncoded prototype lines stay uncoded; never invent business codes.
        unit = row.get("unit") or "件"
        key = (code, unit)
        if key not in self.items:
            self.items[key] = self.create(
                Item, f"{code}:{unit}", code=code, unit=unit,
                name=row.get("name") or row.get("productName") or code,
                model=row.get("model") or "", brand=row.get("brand") or "",
                specification=row.get("specification") or "", kind=kind,
                default_supply=supply(row.get("attribute") or row.get("category")),
                series=series, catalog_product=product,
            )
        return self.items[key]

    def line_fields(self, row, *, quantity=None):
        item = self.item(row)
        return dict(
            item=item, item_code=row.get("code") or "", item_name=row["name"],
            model=row.get("model") or "", brand=row.get("brand") or "",
            unit=row.get("unit") or "件",
            quantity=decimal(row.get("quantity") if quantity is None else quantity),
        )

    def supplier(self, name):
        from ..catalogs.models import Supplier

        if not name or name in ("待定", "待定供应商"):
            return None
        if name not in self.suppliers:
            self.suppliers[name] = self.create(
                Supplier, name, name=name,
                code=f"prototype-{identity('supplier-code', name).hex}",
                external_supplier_id=f"{SOURCE}:{name}",
            )
        return self.suppliers[name]

    def profile(self, ledger, name):
        from ..catalogs.models import SupplierLedgerProfile

        supplier = self.supplier(name)
        if supplier is None:
            return None
        existing = SupplierLedgerProfile.objects.filter(supplier=supplier).first()
        return existing or self.create(
            SupplierLedgerProfile, f"{ledger.pk}:{name}", ledger=ledger,
            supplier=supplier, settlement_snapshot={"source": SOURCE},
        )
