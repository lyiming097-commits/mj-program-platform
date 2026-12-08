from collections import defaultdict

import django.db.models.deletion
from django.db import migrations, models


KINGDEE_BACKUP_KEY = "_migration0010KingdeeCleanup"
RELATION_BACKUP_KEY = "_migration0010RelationCleanup"
CERTIFICATE_BINDING_BACKUP_KEY = "_migration0010CertificateBindingCleanup"
KINGDEE_PLACEHOLDERS = {"", "-", "--", "n/a", "na", "none", "null", "无", "暂无"}
KINGDEE_PAYLOAD_KEYS = (
    "code",
    "kingdeeCode",
    "legacyKingdeeCode",
    "kingdeeCodeConflict",
    "kingdeeCodeConflictReason",
    "kingdeeCodeConflictOwner",
)
RELATION_PAYLOAD_KEYS = (
    "productId",
    "productIds",
    "sourceParameterId",
    "legacySourceParameterId",
    "scope",
    "parameterScope",
)


def text(value):
    return str(value or "").strip()


def payload_snapshot(payload, keys):
    return {
        key: {"present": key in payload, "value": payload.get(key)}
        for key in keys
    }


def restore_payload_snapshot(payload, snapshot):
    for key, state in (snapshot or {}).items():
        if isinstance(state, dict) and state.get("present"):
            payload[key] = state.get("value")
        else:
            payload.pop(key, None)


def kingdee_candidate(product):
    payload = dict(product.payload or {})
    value = text(payload.get("kingdeeCode") or payload.get("code"))
    if value.casefold() in KINGDEE_PLACEHOLDERS:
        return ""
    return value


def quarantine_kingdee_code(Product, product, value, reason, owner_code=""):
    payload = dict(product.payload or {})
    if KINGDEE_BACKUP_KEY not in payload:
        payload[KINGDEE_BACKUP_KEY] = payload_snapshot(payload, KINGDEE_PAYLOAD_KEYS)
    payload["legacyKingdeeCode"] = value
    payload["kingdeeCodeConflict"] = value
    payload["kingdeeCodeConflictReason"] = reason
    if owner_code:
        payload["kingdeeCodeConflictOwner"] = owner_code
    else:
        payload.pop("kingdeeCodeConflictOwner", None)
    payload["code"] = product.code
    payload.pop("kingdeeCode", None)
    Product.objects.filter(pk=product.pk).update(kingdee_code=None, payload=payload)


def backfill_kingdee_codes(Product):
    groups = defaultdict(list)
    for product in Product.objects.all().order_by("id"):
        value = kingdee_candidate(product)
        if not value:
            Product.objects.filter(pk=product.pk).update(kingdee_code=None)
            continue
        if len(value) > 128:
            quarantine_kingdee_code(Product, product, value, "too_long")
            continue
        groups[value.casefold()].append((product, value))

    for rows in groups.values():
        rows.sort(key=lambda item: (item[0].deleted_at is not None, item[0].id))
        owner, owner_value = rows[0]
        Product.objects.filter(pk=owner.pk).update(kingdee_code=owner_value)
        for duplicate, duplicate_value in rows[1:]:
            quarantine_kingdee_code(
                Product,
                duplicate,
                duplicate_value,
                "duplicate",
                owner.code,
            )

    # Let the database collation make the final comparison. MySQL's default
    # collation can consider values equal even when Python's casefold does not.
    conflicts = list(
        Product.objects.exclude(kingdee_code__isnull=True)
        .values("kingdee_code")
        .annotate(total=models.Count("id"))
        .filter(total__gt=1)
    )
    for conflict in conflicts:
        rows = list(Product.objects.filter(kingdee_code=conflict["kingdee_code"]))
        rows.sort(key=lambda item: (item.deleted_at is not None, item.id))
        owner = rows[0]
        for duplicate in rows[1:]:
            quarantine_kingdee_code(
                Product,
                duplicate,
                text(duplicate.kingdee_code),
                "database_collation_duplicate",
                owner.code,
            )


def relation_value(payload, column_value, singular_key, plural_key=""):
    value = text(column_value or payload.get(singular_key))
    if not value and plural_key:
        values = payload.get(plural_key)
        if isinstance(values, list) and values:
            value = text(values[0])
    return value


def clean_product_parameter_relations(Product, Parameter, ProductParameter):
    products = {text(code).casefold(): text(code) for code in Product.objects.values_list("code", flat=True)}
    parameters = {text(code).casefold(): text(code) for code in Parameter.objects.values_list("code", flat=True)}
    rows = list(ProductParameter.objects.all().order_by("id"))
    resolved = {}
    groups = defaultdict(list)

    for row in rows:
        payload = dict(row.payload or {})
        raw_product = relation_value(payload, row.product_id, "productId", "productIds")
        raw_source = relation_value(payload, row.source_parameter_code, "sourceParameterId")
        product_id = products.get(raw_product.casefold()) if raw_product else None
        source_code = parameters.get(raw_source.casefold()) if raw_source else None
        reasons = []
        if raw_product and product_id is None:
            reasons.append("orphan_product")
        if raw_source and source_code is None:
            reasons.append("orphan_source")
        resolved[row.pk] = {
            "row": row,
            "payload": payload,
            "raw_product": raw_product,
            "raw_source": raw_source,
            "product_id": product_id,
            "source_code": source_code,
            "reasons": reasons,
        }
        if product_id and source_code:
            groups[(source_code.casefold(), product_id.casefold())].append(resolved[row.pk])

    for group in groups.values():
        group.sort(key=lambda item: (item["row"].deleted_at is not None, item["row"].id))
        for duplicate in group[1:]:
            duplicate["reasons"].append("duplicate_source_product")
            duplicate["source_code"] = None

    for item in resolved.values():
        row = item["row"]
        payload = item["payload"]
        reasons = item["reasons"]
        product_id = item["product_id"]
        source_code = item["source_code"]
        if reasons:
            payload[RELATION_BACKUP_KEY] = {
                "productId": row.product_id,
                "sourceParameterCode": row.source_parameter_code,
                "payload": payload_snapshot(payload, RELATION_PAYLOAD_KEYS),
                "reasons": reasons,
            }
        if "orphan_product" in reasons:
            payload["productId"] = ""
            payload["productIds"] = []
        elif product_id:
            payload["productId"] = product_id
            payload["productIds"] = [product_id]
        if "orphan_source" in reasons or "duplicate_source_product" in reasons:
            if item["raw_source"]:
                payload["legacySourceParameterId"] = item["raw_source"]
            payload.pop("sourceParameterId", None)
            payload["scope"] = "unique"
            payload["parameterScope"] = "unique"
        elif source_code:
            payload["sourceParameterId"] = source_code
            payload["scope"] = "shared"
            payload["parameterScope"] = "shared"

        ProductParameter.objects.filter(pk=row.pk).update(
            product_id=product_id,
            source_parameter_code=source_code,
            payload=payload,
        )

    conflicts = list(
        ProductParameter.objects.exclude(source_parameter_code__isnull=True)
        .exclude(product_id__isnull=True)
        .values("source_parameter_code", "product_id")
        .annotate(total=models.Count("id"))
        .filter(total__gt=1)
    )
    for conflict in conflicts:
        duplicates = list(
            ProductParameter.objects.filter(
                source_parameter_code=conflict["source_parameter_code"],
                product_id=conflict["product_id"],
            )
        )
        duplicates.sort(key=lambda row: (row.deleted_at is not None, row.id))
        for duplicate in duplicates[1:]:
            payload = dict(duplicate.payload or {})
            backup = payload.get(RELATION_BACKUP_KEY)
            if not isinstance(backup, dict):
                backup = {
                    "productId": duplicate.product_id,
                    "sourceParameterCode": duplicate.source_parameter_code,
                    "payload": payload_snapshot(payload, RELATION_PAYLOAD_KEYS),
                    "reasons": [],
                }
                payload[RELATION_BACKUP_KEY] = backup
            backup.setdefault("reasons", []).append("database_collation_duplicate")
            payload["legacySourceParameterId"] = text(duplicate.source_parameter_code)
            payload.pop("sourceParameterId", None)
            payload["scope"] = "unique"
            payload["parameterScope"] = "unique"
            ProductParameter.objects.filter(pk=duplicate.pk).update(
                source_parameter_code=None,
                payload=payload,
            )


def forwards(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    Parameter = apps.get_model("product_archive", "ProductArchiveParameter")
    ProductParameter = apps.get_model("product_archive", "ProductArchiveProductParameter")
    backfill_kingdee_codes(Product)
    clean_product_parameter_relations(Product, Parameter, ProductParameter)


def backwards(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    ProductParameter = apps.get_model("product_archive", "ProductArchiveProductParameter")

    for product in Product.objects.all().iterator():
        payload = dict(product.payload or {})
        backup = payload.pop(KINGDEE_BACKUP_KEY, None)
        if isinstance(backup, dict):
            restore_payload_snapshot(payload, backup)
            Product.objects.filter(pk=product.pk).update(payload=payload)

    for row in ProductParameter.objects.all().iterator():
        payload = dict(row.payload or {})
        backup = payload.pop(RELATION_BACKUP_KEY, None)
        if isinstance(backup, dict):
            restore_payload_snapshot(payload, backup.get("payload"))
            product_id = backup.get("productId") or ""
            source_code = backup.get("sourceParameterCode") or ""
        else:
            product_id = row.product_id or ""
            source_code = row.source_parameter_code or ""
        ProductParameter.objects.filter(pk=row.pk).update(
            product_id=product_id,
            source_parameter_code=source_code,
            payload=payload,
        )


def backfill_certificate_bindings(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    Certificate = apps.get_model("product_archive", "ProductArchiveCertificate")
    Binding = apps.get_model("product_archive", "ProductArchiveCertificateProduct")
    products = {
        text(code).casefold(): text(code)
        for code in Product.objects.values_list("code", flat=True)
    }
    for certificate in Certificate.objects.all().iterator():
        payload = dict(certificate.payload or {})
        raw_product_ids = certificate.product_ids if isinstance(certificate.product_ids, list) else payload.get("productIds")
        raw_product_ids = raw_product_ids if isinstance(raw_product_ids, list) else []
        owner_product_id = text(certificate.owner_product_id or payload.get("ownerProductId"))
        valid_ids = []
        invalid_ids = []
        for raw_product_id in [owner_product_id, *raw_product_ids]:
            raw_code = text(raw_product_id)
            if not raw_code:
                continue
            canonical_code = products.get(raw_code.casefold())
            if canonical_code:
                if canonical_code not in valid_ids:
                    valid_ids.append(canonical_code)
            elif raw_code not in invalid_ids:
                invalid_ids.append(raw_code)
        canonical_owner = products.get(owner_product_id.casefold()) if owner_product_id else None
        next_owner = canonical_owner if canonical_owner in valid_ids else (valid_ids[0] if valid_ids else "")
        normalized_payload = dict(payload)
        normalized_payload["productIds"] = valid_ids
        normalized_payload["ownerProductId"] = next_owner
        row_changed = (
            certificate.product_ids != valid_ids
            or certificate.owner_product_id != next_owner
            or normalized_payload != payload
        )
        if row_changed and CERTIFICATE_BINDING_BACKUP_KEY not in payload:
            payload[CERTIFICATE_BINDING_BACKUP_KEY] = {
                "productIds": certificate.product_ids,
                "ownerProductId": certificate.owner_product_id,
                "payload": payload_snapshot(payload, ("productIds", "ownerProductId")),
                "invalidProductIds": invalid_ids,
            }
        payload["productIds"] = valid_ids
        payload["ownerProductId"] = next_owner
        if row_changed:
            Certificate.objects.filter(pk=certificate.pk).update(
                product_ids=valid_ids,
                owner_product_id=next_owner,
                payload=payload,
            )
        for index, product_id in enumerate(valid_ids):
            Binding.objects.create(
                certificate_id=certificate.code,
                product_id=product_id,
                is_owner=product_id == next_owner,
                sort_order=index,
            )


def restore_certificate_binding_payloads(apps, schema_editor):
    Certificate = apps.get_model("product_archive", "ProductArchiveCertificate")
    for certificate in Certificate.objects.all().iterator():
        payload = dict(certificate.payload or {})
        backup = payload.pop(CERTIFICATE_BINDING_BACKUP_KEY, None)
        if not isinstance(backup, dict):
            continue
        restore_payload_snapshot(payload, backup.get("payload"))
        Certificate.objects.filter(pk=certificate.pk).update(
            product_ids=backup.get("productIds") or [],
            owner_product_id=backup.get("ownerProductId") or "",
            payload=payload,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0009_sensitive_words"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchiveproduct",
            name="kingdee_code",
            field=models.CharField(blank=True, max_length=128, null=True),
        ),
        migrations.AlterField(
            model_name="productarchiveproductparameter",
            name="source_parameter_code",
            field=models.CharField(blank=True, db_index=True, max_length=128, null=True),
        ),
        migrations.AlterField(
            model_name="productarchiveproductparameter",
            name="product_id",
            field=models.CharField(blank=True, db_index=True, max_length=128, null=True),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="productarchiveproduct",
            name="kingdee_code",
            field=models.CharField(blank=True, max_length=128, null=True, unique=True),
        ),
        migrations.RenameField(
            model_name="productarchiveproductparameter",
            old_name="product_id",
            new_name="product",
        ),
        migrations.AlterField(
            model_name="productarchiveproductparameter",
            name="product",
            field=models.ForeignKey(
                blank=True,
                db_column="product_id",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="archive_parameters",
                to="product_archive.productarchiveproduct",
                to_field="code",
            ),
        ),
        migrations.RenameField(
            model_name="productarchiveproductparameter",
            old_name="source_parameter_code",
            new_name="source_parameter",
        ),
        migrations.AlterField(
            model_name="productarchiveproductparameter",
            name="source_parameter",
            field=models.ForeignKey(
                blank=True,
                db_column="source_parameter_code",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="product_copies",
                to="product_archive.productarchiveparameter",
                to_field="code",
            ),
        ),
        migrations.CreateModel(
            name="ProductArchiveCertificateProduct",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("is_owner", models.BooleanField(default=False)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("certificate", models.ForeignKey(
                    db_column="certificate_code",
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="product_bindings",
                    to="product_archive.productarchivecertificate",
                    to_field="code",
                )),
                ("product", models.ForeignKey(
                    db_column="product_code",
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="certificate_bindings",
                    to="product_archive.productarchiveproduct",
                    to_field="code",
                )),
            ],
            options={
                "db_table": "product_archive_certificate_product",
                "ordering": ["sort_order", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="productarchivecertificateproduct",
            constraint=models.UniqueConstraint(
                fields=("certificate", "product"),
                name="uq_certificate_product_binding",
            ),
        ),
        migrations.RunPython(backfill_certificate_bindings, restore_certificate_binding_payloads),
        migrations.AddConstraint(
            model_name="productarchiveproductparameter",
            constraint=models.UniqueConstraint(
                fields=("source_parameter", "product"),
                name="uq_product_parameter_source_product",
            ),
        ),
    ]
