"""Atomic material upserts shared by scheduled and on-demand synchronization."""

from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..audit.services import log
from ..catalogs.models import Item
from ..shared.services import touch
from ..bom.product_archive_client import ProductArchiveClientError
from .models import MaterialSyncBinding, MaterialSyncState

SERVICE_ACTOR = SimpleNamespace(user_id="service:product-archive-sync", actor_user_id="service:product-archive-sync", is_proxy=False)
SUPPLIES = {"外购": "buy", "自制": "make", "委外": "outsource"}
OWNED_FIELDS = ("code", "name", "model", "specification", "unit", "default_supply", "enabled")


def locked_state():
    MaterialSyncState.objects.get_or_create(source="product-archive")
    return MaterialSyncState.objects.select_for_update().get(source="product-archive")


def validate_envelope(row):
    try:
        if not str(row["id"]).isdigit():
            raise ValueError()
        material_id = int(row["id"])
        revision = parse_datetime(row["updatedAt"])
        if not 0 < material_id <= 9223372036854775807 or revision is None or timezone.is_naive(revision):
            raise ValueError()
        if not isinstance(row.get("deleted"), bool):
            raise ValueError()
        return material_id, revision
    except (KeyError, TypeError, ValueError):
        raise ProductArchiveClientError("物料来源缺少有效 ID、更新时间或废弃状态", code="PRODUCT_ARCHIVE_INVALID_RESPONSE") from None


def _unit_fill_allowed(item, unit):
    if not item or item.unit or not unit:
        return False
    replicas = {'materialsyncbinding', 'warehouseinventoryfact', 'warehousematerialthreshold', 'inventorysnapshot'}
    return not any(relation.related_model.objects.filter(**{relation.field.name:item}).exists()
        for relation in Item._meta.related_objects if relation.related_model._meta.model_name not in replicas)


def _problem(row, item):
    for key, maximum in (("materialCode", 128), ("materialName", 255), ("materialSpec", 500), ("unit", 32)):
        value = row.get(key)
        if not isinstance(value, str) or len(value) > maximum or (key in ("materialCode", "materialName") and not value.strip()):
            return "INVALID_SOURCE_MATERIAL", f"产品档案物料 {row['id']} 的编码、名称、规格或单位无效，请在产品档案修正"
    if row.get("supplyType") not in SUPPLIES:
        return "INVALID_MATERIAL_SUPPLY", f"物料 {row['materialCode']} 的供给类型无效，请在产品档案修正"
    code, unit = row["materialCode"].strip(), row["unit"]
    if item and (item.code != code or item.unit != unit and not _unit_fill_allowed(item, unit)):
        return "MATERIAL_IDENTITY_CHANGED", f"物料 {code} 的编码或单位与原绑定发生变化，不能自动替换采购物料身份"
    if Item.objects.filter(code=code).exclude(unit=unit).exclude(pk=item.pk if item else None).exists():
        return "MATERIAL_UNIT_CONFLICT", f"物料 {code} 在采购侧存在不同单位，需先核对物料身份"
    return None


def _apply(row, material_id, revision):
    binding = MaterialSyncBinding.objects.select_for_update().filter(pk=material_id).first()
    if binding and revision < binding.observed_revision:
        return "unchanged"
    item = Item.objects.select_for_update().filter(pk=binding.item_id).first() if binding and binding.item_id else None
    if binding is None:
        binding = MaterialSyncBinding(source_material_id=material_id, observed_revision=revision)
    if binding.observed_revision == revision and binding.source_snapshot == row and binding.status in {"ready", "disabled"}:
        return "unchanged"
    binding.observed_revision = revision
    binding.source_snapshot = row
    binding.synced_at = timezone.now()
    binding.error_code = binding.error_message = ""
    if row["deleted"]:
        if item and item.enabled:
            item.enabled = False
            touch(item, SERVICE_ACTOR)
            log(SERVICE_ACTOR, item, "material_sync_disabled", {"sourceMaterialId": material_id})
        binding.status = "disabled"
        binding.applied_revision = revision
        binding.save()
        return "disabled"
    problem = _problem(row, item)
    if problem is None and item is None:
        item = Item.objects.select_for_update().filter(code=row["materialCode"].strip(), unit=row["unit"]).first()
        if item and MaterialSyncBinding.objects.filter(item=item).exclude(pk=material_id).exists():
            problem = ("MATERIAL_SOURCE_CONFLICT", f"物料 {item.code} 已绑定其他来源物料，不能自动合并")
        if item and item.origin == "procurement_manual":
            problem = ("MATERIAL_SOURCE_CONFLICT", f"物料 {item.code} 为采购自建辅料，不能由产品档案自动覆盖")
    if problem:
        binding.status = "blocked"
        binding.error_code, binding.error_message = problem
        binding.save()
        return "blocked"
    values = {
        "code": row["materialCode"].strip(), "name": row["materialName"].strip(),
        "model": row["materialSpec"], "specification": row["materialSpec"], "unit": row["unit"],
        "default_supply": SUPPLIES[row["supplyType"]], "enabled": True,
    }
    created = item is None
    changed = created or any(getattr(item, key) != value for key, value in values.items())
    if created:
        item = Item.objects.create(**values, kind="semi_finished" if row.get("materialCategory") == "组件" else "material", created_by_user_id=SERVICE_ACTOR.user_id)
    elif changed:
        for key, value in values.items():
            setattr(item, key, value)
        touch(item, SERVICE_ACTOR)
    if changed:
        log(SERVICE_ACTOR, item, "material_sync_created" if created else "material_sync_updated", {"sourceMaterialId": material_id, "revision": row["updatedAt"]})
    binding.item = item
    binding.applied_revision = revision
    binding.status = "ready"
    binding.save()
    return "created" if created else "updated" if changed else "unchanged"


@transaction.atomic
def apply_materials(rows):
    # Serialize source identity matching, including the first insert. No network I/O here.
    locked_state()
    envelopes = [(row, *validate_envelope(row)) for row in rows]
    counts = {key: 0 for key in ("created", "updated", "unchanged", "disabled", "blocked")}
    # The state mutex serializes all source-binding writers. Unchanged rows
    # require no Item locks; changed rows keep the existing validation/audit path.
    bindings = MaterialSyncBinding.objects.in_bulk([value[1] for value in envelopes])
    for row, material_id, revision in sorted(envelopes, key=lambda value: value[1]):
        binding = bindings.get(material_id)
        if binding and (revision < binding.observed_revision or
                binding.observed_revision == revision and binding.source_snapshot == row
                and binding.status in {'ready', 'disabled'}):
            counts['unchanged'] += 1
        else:
            counts[_apply(row, material_id, revision)] += 1
            # Duplicate source IDs within an envelope must see the previous write.
            bindings[material_id] = MaterialSyncBinding.objects.get(pk=material_id)
    return counts
