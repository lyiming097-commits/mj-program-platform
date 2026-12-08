"""Current archive ownership, with stored data used only as the last known fallback.

Reads use one complete, unscoped Redis generation (never the upstream API). Caller
permissions still apply to the business queryset before anything is serialized.
"""
from django.db import transaction
from django.db.models import Q

from . import product_archive_client


FIELDS = {
    "product_domain_name": "productDomain",
    "product_category_a_name": "categoryA",
    "product_category_b_name": "categoryB",
    "product_name_snapshot": "name",
    "product_kingdee_code_snapshot": "kingdeeCode",
}
PATH_FILTERS = {
    "productDomain": "product_domain_name",
    "productCategoryA": "product_category_a_name",
    "productCategoryB": "product_category_b_name",
}


class ArchiveOwnership:
    def __init__(self, snapshot=None, allowed_product_ids=None):
        self.available = True
        self.allowed_product_ids = None if allowed_product_ids is None else {int(value) for value in allowed_product_ids}
        if snapshot is None:
            try:
                snapshot = product_archive_client.fetch_product_catalog()
            except product_archive_client.ProductCatalogError:
                snapshot = {}
                self.available = False
        self.products = {int(row["productArchiveId"]): row for row in snapshot.get("items", [])}

    @staticmethod
    def _value(item, field, default=None):
        if isinstance(item, dict):
            return item.get(field, default)
        return getattr(item, field, default)

    def product(self, item):
        if self._value(item, "product_source", "archive") != "archive":
            return None
        if self._value(item, "product_scope_level", "product") != "product":
            return None
        product_id = self._value(item, "product_archive_id")
        if self.allowed_product_ids is not None and int(product_id or 0) not in self.allowed_product_ids:
            return None
        return self.products.get(product_id)

    def deleted(self, item):
        product_id = self._value(item, "product_archive_id")
        if (not self.available or self._value(item, "product_source", "archive") != "archive"
                or self._value(item, "product_scope_level", "product") != "product" or not product_id):
            return None
        if self.allowed_product_ids is not None and int(product_id) not in self.allowed_product_ids:
            return None
        return self.product(item) is None

    def payload(self, item):
        row = self.product(item)
        values = {field: row.get(key, "") if row is not None else self._value(item, field, "")
                  for field, key in FIELDS.items()}
        result = {
            "productDomain": values["product_domain_name"],
            "productCategoryA": values["product_category_a_name"],
            "productCategoryB": values["product_category_b_name"],
            "product": values["product_name_snapshot"],
            "productKingdeeCode": values["product_kingdee_code_snapshot"],
            "productIsDeleted": self.deleted(item),
            "productIsActive": row.get("isActive") if row is not None else None,
        }
        path = [("productDomain", result["productDomain"]), ("categoryA", result["productCategoryA"]),
                ("categoryB", result["productCategoryB"])]
        level_four = row.get("levelFour", "") if row is not None else self._value(item, "product_level_four_name", "")
        if level_four:
            result["levelFour"] = level_four
            path.append(("levelFour", level_four))
        if self._value(item, "product_archive_id"):
            path.append(("product", result["product"]))
        result["productPath"] = [{"kind": kind, "name": name} for kind, name in path if name]
        return result

    def live_query(self):
        product_ids = set(self.products)
        if self.allowed_product_ids is not None:
            product_ids.intersection_update(self.allowed_product_ids)
        return Q(product_source="archive", product_scope_level="product", product_archive_id__in=product_ids)

    def path_query(self, filters, *, include_fourth=False):
        paths = {field: str(filters[key]) for key, field in PATH_FILTERS.items() if filters.get(key)}
        if include_fourth and filters.get("levelFour"):
            paths["product_level_four_name"] = str(filters["levelFour"])
        if not paths:
            return Q()
        matching = [pk for pk, row in self.products.items()
                    if all(str(row.get("levelFour" if field == "product_level_four_name" else FIELDS[field], "")) == value for field, value in paths.items())]
        return ((self.live_query() & Q(product_archive_id__in=matching))
                | (~self.live_query() & Q(**paths)))

    def search_query(self, value, *, include_fourth=False):
        query = Q(pk__in=[])
        fields = {**FIELDS, "product_level_four_name": "levelFour"} if include_fourth else FIELDS
        for field in fields:
            query |= Q(**{f"{field}__icontains": value})
        term = str(value).casefold()
        matching = [pk for pk, row in self.products.items()
                    if any(term in str(row.get(key, "")).casefold() for key in fields.values())]
        return ((self.live_query() & Q(product_archive_id__in=matching))
                | (~self.live_query() & query))


def archive_ownership(context=None):
    context = context if context is not None else {}
    # DRF creates separate serializer contexts; share the generation with the
    # request's queryset and nested serializers without any process-wide cache.
    request = context.get("request")
    cache = getattr(request, "_archive_ownership_context", None) if request is not None else context
    if cache is None:
        cache = {}
        request._archive_ownership_context = cache
    if "_archive_ownership" not in cache:
        allowed = None
        if request is not None:
            from ..access.permission_service import get_request_catalog_product_ids
            from ..shared.authentication import raw_request
            allowed = get_request_catalog_product_ids(raw_request(request))
        cache["_archive_ownership"] = ArchiveOwnership(allowed_product_ids=allowed)
    return cache["_archive_ownership"]


def current_product_identity(product, ownership=None):
    """Resolve a project's/version's concrete product before scope matching."""
    if product.get("product_source") != "archive" or not product.get("product_archive_id"):
        return product
    ownership = ownership or ArchiveOwnership()
    row = ownership.products.get(int(product["product_archive_id"]))
    if row is None:
        return product
    return {**product, "product_level_four_name": row.get("levelFour", ""), **{field: row.get(key, "") for field, key in FIELDS.items()}}


@transaction.atomic
def synchronize_archive_requirements(snapshot):
    """Persist the last valid path across existing ownership snapshots.

    Requirements, projects, product links and version branches update together;
    business revisions and audit history remain untouched. A failed transaction
    is retried from the same staged generation before another refresh is fetched.
    """
    from ..requirements.archive_classification import lock_archive_classification
    from ..requirements.models import DevelopmentRequirement
    from ..projects.models import DevelopmentProject, ProjectProduct
    from ..software_defects.models import SoftwareDefect
    from ..versions.models import VersionBranch

    lock_archive_classification()
    products = ArchiveOwnership(snapshot).products
    if not products:
        return

    def synchronize_model(model, *, keep_path_snapshot=False):
        manager = getattr(model, "all_objects", model._base_manager)
        filters = {"product_source": "archive", "product_archive_id__in": products}
        if "product_scope_level" in {field.name for field in model._meta.fields}:
            filters["product_scope_level"] = "product"
        rows = manager.select_for_update().filter(**filters).order_by("pk")
        mapped_fields = dict(FIELDS)
        if model is DevelopmentRequirement:
            mapped_fields["product_level_four_name"] = "levelFour"
        fields = list(mapped_fields)
        if keep_path_snapshot:
            fields.append("product_path_snapshot")
        batch = []
        for item in rows.iterator(chunk_size=500):
            current = products[item.product_archive_id]
            changed = False
            for field, key in mapped_fields.items():
                value = current.get(key, "")
                if getattr(item, field) != value:
                    setattr(item, field, value)
                    changed = True
            if keep_path_snapshot:
                path = [
                    {"kind": kind, "name": current.get(key, "")}
                    for kind, key in (("productDomain", "productDomain"), ("categoryA", "categoryA"),
                                      ("categoryB", "categoryB"), ("product", "name"))
                    if current.get(key, "")
                ]
                if item.product_path_snapshot != path:
                    item.product_path_snapshot = path
                    changed = True
            if not changed:
                continue
            batch.append(item)
            if len(batch) == 500:
                manager.bulk_update(batch, fields, batch_size=500)
                batch = []
        if batch:
            manager.bulk_update(batch, fields, batch_size=500)

    for model in (DevelopmentRequirement, SoftwareDefect):
        synchronize_model(model)
    synchronize_model(DevelopmentProject)
    synchronize_model(ProjectProduct, keep_path_snapshot=True)
    synchronize_model(VersionBranch)
