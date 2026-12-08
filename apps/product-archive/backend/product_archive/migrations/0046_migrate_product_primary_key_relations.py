from __future__ import annotations

import re

from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError
import django.db.models.deletion


LEGACY_PRODUCT_CODE_RE = re.compile(r"^(?:SRC|PROD)-", re.IGNORECASE)
LEGACY_PRODUCT_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:SRC|PROD)-[A-Za-z0-9_.-]+(?![A-Za-z0-9])",
    re.IGNORECASE,
)
PRODUCT_FILE_PATH_RE = re.compile(
    r"(?P<prefix>/files/product_archive/(?:product_images|product_documents)/)"
    r"(?P<product_code>(?:SRC|PROD)-[^/?#]+)",
    re.IGNORECASE,
)
PRODUCT_API_PATH_RE = re.compile(
    r"(?P<prefix>/api/(?:product-archive|internal/product-catalog)/products/)"
    r"(?P<product_code>(?:SRC|PROD)-[^/?#]+)",
    re.IGNORECASE,
)

PRODUCT_ROOT_IDENTITY_KEYS = {
    "id",
    "internalId",
    "databaseId",
    "productPk",
    "code",
    "productCode",
    "kingdee",
    "kingdeeCode",
    "kingdee_code",
    "sourceKingdee",
    "source_kingdee",
    "sourceProductId",
    "source_product_id",
    "sourceProductCode",
    "source_product_code",
    "archiveProductId",
    "archive_product_id",
    "legacyKingdeeCode",
    "kingdeeCodeConflict",
    "kingdeeCodeConflictReason",
    "kingdeeCodeConflictOwner",
}

PRODUCT_SCALAR_RELATION_KEYS = {
    "productId": "productId",
    "product_id": "productId",
    "ownerProductId": "ownerProductId",
    "owner_product_id": "ownerProductId",
    "sourceProductId": "productId",
    "source_product_id": "productId",
    "archiveProductId": "productId",
    "archive_product_id": "productId",
    "productPk": "productId",
    "databaseId": "productId",
}

PRODUCT_LIST_RELATION_KEYS = {
    "productIds": "productIds",
    "product_ids": "productIds",
    "optionalProductIds": "optionalProductIds",
    "optional_product_ids": "optionalProductIds",
    "sourceProductIds": "productIds",
    "source_product_ids": "productIds",
    "archiveProductIds": "productIds",
    "archive_product_ids": "productIds",
}


def _text(value):
    return str(value or "").strip()


def _normalize_product_identity(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    StandardBom = apps.get_model("product_archive", "ProductArchiveStandardBom")
    BomMaterial = apps.get_model("product_archive", "ProductArchiveProductBomMaterial")
    BomCombination = apps.get_model("product_archive", "ProductArchiveProductBomCombination")
    ProductParameter = apps.get_model("product_archive", "ProductArchiveProductParameter")
    Parameter = apps.get_model("product_archive", "ProductArchiveParameter")
    Certificate = apps.get_model("product_archive", "ProductArchiveCertificate")
    CertificateProduct = apps.get_model("product_archive", "ProductArchiveCertificateProduct")
    History = apps.get_model("product_archive", "ProductArchiveHistory")
    CategoryTree = apps.get_model("product_archive", "ProductArchiveCategoryTree")
    BomGroup = apps.get_model("product_archive", "ProductArchiveBomGroup")
    StandardBomNode = apps.get_model("product_archive", "ProductArchiveStandardBomNode")

    products = list(Product.objects.all().order_by("pk"))
    code_to_id = {
        _text(product.code).casefold(): int(product.pk)
        for product in products
        if _text(product.code)
    }
    valid_ids = {int(product.pk) for product in products}
    known_product_code_pattern = re.compile(
        "|".join(
            re.escape(code)
            for code in sorted(code_to_id, key=len, reverse=True)
        ),
        re.IGNORECASE,
    ) if code_to_id else None
    errors = []

    def add_error(message):
        if message and message not in errors:
            errors.append(message)

    def resolve_product_id(raw, *, required=False, context="产品关系"):
        value = "" if raw is None or isinstance(raw, bool) else _text(raw)
        if not value:
            if required:
                add_error(f"{context}: 产品ID为空")
            return None
        mapped = code_to_id.get(value.casefold())
        if mapped is not None:
            return mapped
        if re.fullmatch(r"[1-9][0-9]*", value) and int(value) in valid_ids:
            return int(value)
        if required:
            add_error(f"{context}: 无法映射 {value}")
        return None

    def resolve_product_ids(raw, *, context):
        if raw in (None, ""):
            return []
        if not isinstance(raw, list):
            add_error(f"{context}: 必须是数组")
            return []
        result = []
        for index, value in enumerate(raw):
            resolved = resolve_product_id(
                value,
                required=bool(_text(value)),
                context=f"{context}[{index}]",
            )
            if resolved is not None and resolved not in result:
                result.append(resolved)
        return result

    product_parameter_rows = list(ProductParameter.objects.all().order_by("pk"))
    occupied_parameter_codes = {
        _text(value).casefold(): None
        for value in Parameter.objects.values_list("code", flat=True)
        if _text(value)
    }
    occupied_parameter_codes.update({
        _text(row.code).casefold(): row.pk
        for row in product_parameter_rows
        if _text(row.code)
    })
    parameter_code_map = {}
    parameter_code_updates = []
    suffix_candidates = sorted(code_to_id, key=len, reverse=True)
    for row in product_parameter_rows:
        old_code = _text(row.code)
        old_code_key = old_code.casefold()
        if occupied_parameter_codes.get(old_code_key) == row.pk:
            occupied_parameter_codes.pop(old_code_key, None)
        product_id = resolve_product_id(
            row.product_id,
            required=False,
            context=f"product parameter id={row.pk}.product",
        )
        base_code = old_code
        if product_id is not None:
            for old_product_code in suffix_candidates:
                suffix = f"__{old_product_code}"
                if old_code.casefold().endswith(suffix):
                    base_code = f"{old_code[:-len(suffix)]}__{product_id}"
                    break
        if LEGACY_PRODUCT_TOKEN_RE.search(base_code):
            base_code = f"PARAM-COPY-{row.pk}__{product_id or 'unbound'}"
        base_code = base_code[:128] or f"PARAM-COPY-{row.pk}"
        next_code = base_code
        suffix_index = 1
        while next_code.casefold() in occupied_parameter_codes:
            suffix = f"__copy-{row.pk}" if suffix_index == 1 else f"__copy-{row.pk}-{suffix_index}"
            next_code = f"{base_code[:128 - len(suffix)]}{suffix}"
            suffix_index += 1
        occupied_parameter_codes[next_code.casefold()] = row.pk
        parameter_code_map[old_code.casefold()] = next_code
        parameter_code_updates.append((row, next_code, product_id))

    def rewrite_file_path(value):
        if not isinstance(value, str) or (
            "/files/product_archive/" not in value
            and "/api/product-archive/products/" not in value
            and "/api/internal/product-catalog/products/" not in value
        ):
            return value

        def replace(match):
            old_code = match.group("product_code")
            product_id = code_to_id.get(old_code.casefold())
            if product_id is None:
                add_error(f"产品媒体路径无法映射: {old_code}")
                return match.group(0)
            return f"{match.group('prefix')}{product_id}"

        value = PRODUCT_FILE_PATH_RE.sub(replace, value)
        return PRODUCT_API_PATH_RE.sub(replace, value)

    def rewrite_payload(value, *, product_root=False):
        if isinstance(value, dict):
            result = {}
            for raw_key, child in value.items():
                key = str(raw_key)
                if product_root and key in PRODUCT_ROOT_IDENTITY_KEYS:
                    continue
                if key in PRODUCT_SCALAR_RELATION_KEYS:
                    resolved = resolve_product_id(
                        child,
                        required=bool(_text(child)),
                        context=key,
                    )
                    result[PRODUCT_SCALAR_RELATION_KEYS[key]] = resolved
                    continue
                if key in PRODUCT_LIST_RELATION_KEYS:
                    result[PRODUCT_LIST_RELATION_KEYS[key]] = resolve_product_ids(
                        child,
                        context=key,
                    )
                    continue
                next_key = str(code_to_id[key.casefold()]) if key.casefold() in code_to_id else key
                next_key = parameter_code_map.get(next_key.casefold(), next_key)
                result[next_key] = rewrite_payload(child)
            return result
        if isinstance(value, list):
            return [rewrite_payload(item) for item in value]
        if isinstance(value, str):
            parameter_code = parameter_code_map.get(value.casefold())
            if parameter_code is not None:
                return parameter_code
            return rewrite_file_path(value)
        return value

    def rewrite_history_payload(value):
        """Rewrite legacy product tokens inside human-readable history only."""
        def replace_known_product_codes(source):
            if not known_product_code_pattern:
                return source
            return known_product_code_pattern.sub(
                lambda match: str(code_to_id[match.group(0).casefold()]),
                source,
            )

        rewritten = rewrite_payload(value)
        if isinstance(rewritten, dict):
            return {
                replace_known_product_codes(str(key)): rewrite_history_payload(child)
                for key, child in rewritten.items()
            }
        if isinstance(rewritten, list):
            return [rewrite_history_payload(child) for child in rewritten]
        if isinstance(rewritten, str):
            return replace_known_product_codes(rewritten)
        return rewritten

    relation_models = (
        (StandardBom, True),
        (BomMaterial, True),
        (BomCombination, True),
        (ProductParameter, False),
        (CertificateProduct, True),
    )
    for model, required in relation_models:
        for row in model.objects.all().iterator():
            resolved = resolve_product_id(
                row.product_id,
                required=required or bool(_text(row.product_id)),
                context=f"{model._meta.db_table} id={row.pk}.product",
            )
            row.product_record_id = resolved
            row.save(update_fields=["product_record"])

    for row in Certificate.objects.all().iterator():
        product_ids = resolve_product_ids(
            row.product_ids,
            context=f"certificate id={row.pk}.productIds",
        )
        owner_product_id = resolve_product_id(
            row.owner_product_id,
            required=bool(_text(row.owner_product_id)),
            context=f"certificate id={row.pk}.ownerProductId",
        )
        if owner_product_id is None and product_ids:
            owner_product_id = product_ids[0]
        payload = rewrite_payload(row.payload if isinstance(row.payload, dict) else {})
        payload["productIds"] = product_ids
        payload["ownerProductId"] = owner_product_id
        row.owner_product_pk = owner_product_id
        row.product_ids = product_ids
        row.payload = payload
        row.save(update_fields=["owner_product_pk", "product_ids", "payload"])

    for row in Parameter.objects.all().iterator():
        product_ids = resolve_product_ids(
            row.product_ids,
            context=f"parameter id={row.pk}.productIds",
        )
        payload = rewrite_payload(row.payload if isinstance(row.payload, dict) else {})
        payload["productIds"] = product_ids
        row.product_ids = product_ids
        row.payload = payload
        row.save(update_fields=["product_ids", "payload"])

    for row, next_code, product_id in parameter_code_updates:
        payload = rewrite_payload(row.payload if isinstance(row.payload, dict) else {})
        payload["id"] = next_code
        payload["productId"] = product_id
        payload["productIds"] = [product_id] if product_id is not None else []
        row.code = next_code
        row.payload = payload
        row.save(update_fields=["code", "payload"])

    for row in products:
        payload = rewrite_payload(
            row.payload if isinstance(row.payload, dict) else {},
            product_root=True,
        )
        kingdee_code = _text(row.kingdee_code)
        if not kingdee_code or LEGACY_PRODUCT_CODE_RE.match(kingdee_code):
            kingdee_code = None
        row.kingdee_code = kingdee_code
        row.payload = payload
        row.save(update_fields=["kingdee_code", "payload"])

    for row in History.objects.all().iterator():
        target_type = _text(row.target_type).casefold()
        if target_type == "product":
            resolved = resolve_product_id(
                row.target_id,
                required=bool(_text(row.target_id)),
                context=f"history id={row.pk}.targetId",
            )
            target_id = str(resolved) if resolved is not None else ""
        elif target_type == "parameter":
            target_id = parameter_code_map.get(_text(row.target_id).casefold(), _text(row.target_id))
        else:
            target_id = _text(row.target_id)
        payload = rewrite_history_payload(row.payload if isinstance(row.payload, dict) else {})
        payload["targetId"] = target_id
        row.target_id = target_id
        row.payload = payload
        row.save(update_fields=["target_id", "payload"])

    for model, field_name in (
        (CategoryTree, "items"),
        (BomGroup, "scopes"),
        (BomGroup, "payload"),
        (StandardBomNode, "source_payload"),
    ):
        for row in model.objects.all().iterator():
            current = getattr(row, field_name)
            rewritten = rewrite_payload(current)
            if rewritten != current:
                setattr(row, field_name, rewritten)
                row.save(update_fields=[field_name])

    normalized_kingdee = {}
    for row in Product.objects.exclude(kingdee_code__isnull=True).exclude(kingdee_code="").iterator():
        key = _text(row.kingdee_code).casefold()
        existing_id = normalized_kingdee.get(key)
        if existing_id is not None and existing_id != row.pk:
            add_error(f"重复金蝶代码 {_text(row.kingdee_code)}: 产品 {existing_id} 与 {row.pk}")
        normalized_kingdee[key] = row.pk

    if errors:
        raise RuntimeError(
            "产品身份迁移发现无法安全映射的数据，请先处理：" + "; ".join(errors[:50])
        )


def _irreversible(*args, **kwargs):
    raise IrreversibleError(
        "产品身份清理会删除旧内部编号列，不能直接回滚；请恢复迁移前数据库备份。"
    )


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0045_prepare_product_primary_key_relations"),
    ]

    operations = [
        migrations.RunPython(_normalize_product_identity, _irreversible),
    ]
