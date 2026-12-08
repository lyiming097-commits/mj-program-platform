from types import SimpleNamespace
from copy import deepcopy
import json

from django.test import RequestFactory


class TestEmployeeManager:
    @staticmethod
    def create(*, user_id: str, name: str = "", **_kwargs):
        return SimpleNamespace(user_id=user_id, name=name)


class TestEmployee:
    objects = TestEmployeeManager()


class AdminRequestFactory(RequestFactory):
    def request(self, **request):
        result = super().request(**request)
        result.auth_user_id = "U-TEST-SYSTEM-ADMIN"
        result.auth_user_name = "测试系统管理员"
        result.auth_actor_user_id = result.auth_user_id
        result.auth_actor_name = result.auth_user_name
        result.auth_is_proxy = False
        result.auth_is_system_admin = True
        result.auth_can_use_system_admin = True
        result.auth_department_ids = set()
        return result

    def delete(self, path, data=None, content_type="application/octet-stream", **extra):
        if data is None and str(path).startswith("/api/product-archive/"):
            data = json.dumps(add_current_revisions(path, {}), ensure_ascii=False)
            content_type = "application/json"
        return super().delete(path, data=data, content_type=content_type, **extra)


def set_business_identity(request, user_id: str, department_ids=None):
    request.auth_user_id = user_id
    request.auth_user_name = user_id
    request.auth_actor_user_id = user_id
    request.auth_actor_name = user_id
    request.auth_is_proxy = False
    request.auth_is_system_admin = False
    request.auth_can_use_system_admin = False
    request.auth_department_ids = {str(value) for value in (department_ids or [])}
    return request


def close_response_resources(response):
    for closer in list(getattr(response, "_resource_closers", [])):
        closer()
    response._resource_closers = []


def add_current_revisions(path, payload=None):
    from .models import (
        ProductArchiveCertificate,
        ProductArchiveConfigurationRevision,
        ProductArchiveParameter,
        ProductArchiveProduct,
        ProductArchiveBaseBomMaterial,
        ProductArchiveProductParameter,
        ProductArchiveSensitiveWord,
    )

    result = deepcopy(payload or {})

    def product_for_id(value):
        try:
            product_id = int(str(value or "").strip())
        except (TypeError, ValueError):
            return None
        return ProductArchiveProduct.objects.filter(pk=product_id).first() if product_id > 0 else None
    if path.endswith("/product-field-permissions/"):
        state, _ = ProductArchiveConfigurationRevision.objects.get_or_create(
            key="product-field-permissions",
            defaults={"revision": 1},
        )
        result.setdefault("revision", state.revision)
    if path.endswith("/categories/"):
        state, _ = ProductArchiveConfigurationRevision.objects.get_or_create(
            key="categories",
            defaults={"revision": 1},
        )
        result.setdefault("revision", state.revision)
    if path.endswith("/price-factor-defaults/"):
        state, _ = ProductArchiveConfigurationRevision.objects.get_or_create(
            key="price-factor-defaults",
            defaults={"revision": 1},
        )
        result.setdefault("revision", state.revision)
    if path.endswith("/bom-permissions/"):
        state, _ = ProductArchiveConfigurationRevision.objects.get_or_create(
            key="base-bom-maintenance",
            defaults={"revision": 1},
        )
        result.setdefault("revision", state.revision)
    if path.endswith("/replace-all/"):
        state, _ = ProductArchiveConfigurationRevision.objects.get_or_create(
            key="categories",
            defaults={"revision": 1},
        )
        result.setdefault("categoryRevision", state.revision)
    if path.endswith("/certificate-bindings/"):
        product = product_for_id(result.get("productId"))
        if product is not None:
            result.setdefault("productRevision", product.updated_at.isoformat())
        revisions = dict(result.get("certificateRevisions") or {})
        for certificate in ProductArchiveCertificate.objects.filter(code__in=result.get("certificateIds") or []):
            revisions.setdefault(certificate.code, certificate.updated_at.isoformat())
        if revisions:
            result["certificateRevisions"] = revisions
    if path.endswith("/product-bom-bindings/"):
        product = product_for_id(result.get("productId"))
        if product is not None:
            result.setdefault("productRevision", product.updated_at.isoformat())
        material_ids = result.get("materialIds") or result.get("bomIds") or []
        revisions = dict(result.get("materialRevisions") or result.get("bomRevisions") or {})
        for material in ProductArchiveBaseBomMaterial.objects.filter(pk__in=material_ids):
            revisions.setdefault(str(material.pk), material.updated_at.isoformat())
        if revisions:
            result["materialRevisions"] = revisions
    if path.endswith("/parameter-bindings/"):
        product_ids = {str(value) for value in result.get("productIds") or [] if str(value)}
        original_id = str(result.get("originalId") or "")
        if original_id:
            product_ids.update(
                str(value)
                for value in ProductArchiveProductParameter.objects.filter(
                    source_parameter_id=original_id,
                    deleted_at__isnull=True,
                ).values_list("product_id", flat=True)
                if str(value)
            )
        revisions = dict(result.get("productRevisions") or {})
        # Keep invalid IDs in the request so the endpoint can reject them, but
        # do not pass them to Django's integer PK lookup while adding test
        # revisions. The helper must not fail before the view is exercised.
        valid_product_ids = []
        for product_id in product_ids:
            try:
                parsed_product_id = int(product_id)
            except (TypeError, ValueError):
                continue
            if parsed_product_id > 0:
                valid_product_ids.append(parsed_product_id)
        for product in ProductArchiveProduct.objects.filter(pk__in=valid_product_ids):
            revisions.setdefault(str(product.pk), product.updated_at.isoformat())
        result["productRevisions"] = revisions
        master = ProductArchiveParameter.objects.filter(code=original_id).first() if original_id else None
        if master is not None and isinstance(result.get("parameter"), dict):
            result["parameter"].setdefault("revision", master.updated_at.isoformat())
    if path.endswith("/product-parameter-bindings/"):
        product = product_for_id(result.get("productId"))
        if product is not None:
            result.setdefault("productRevision", product.updated_at.isoformat())
    if "/sensitive-words/" in path:
        try:
            sensitive_word_id = int(path.rstrip("/").rsplit("/", 1)[-1])
        except ValueError:
            sensitive_word_id = 0
        item = ProductArchiveSensitiveWord.objects.filter(pk=sensitive_word_id).first()
        if item is not None:
            result.setdefault("revision", item.updated_at.isoformat())
    clean_parts = str(path).split("?", 1)[0].strip("/").split("/")
    if len(clean_parts) >= 4:
        resource, code = clean_parts[-2], clean_parts[-1]
        model = {
            "products": ProductArchiveProduct,
            "parameters": ProductArchiveParameter,
            "product-parameters": ProductArchiveProductParameter,
            "certificates": ProductArchiveCertificate,
        }.get(resource)
        if model is not None:
            item = product_for_id(code) if model is ProductArchiveProduct else model.objects.filter(code=code).first()
            if item is not None:
                result.setdefault("revision", item.updated_at.isoformat())
    return result
