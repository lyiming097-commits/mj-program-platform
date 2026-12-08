"""Read-only projection of categories already bound by product synchronization."""
from ..catalogs.models import ProductSeries
from ..product_sync.models import ProductSyncBinding


def assignment_series():
    return ProductSeries.objects.filter(enabled=True, source_category_id__isnull=False, source_category_level=3)


def category_needs_purchaser(path):
    """Engineering is a product domain, but needs no category purchaser rule."""
    return not any(
        part.get("level") == 1 and str(part.get("name", "")).strip() == "配套工程"
        for part in path if isinstance(part, dict)
    )


def assignment_categories(*, include_non_purchasing=False):
    series = list(assignment_series().order_by("name", "id"))
    paths = {}
    # A failed observation must not move a previously applied category. Deleted
    # products still carry useful provenance for an already synchronized series.
    bindings = ProductSyncBinding.objects.filter(
        catalog_product__series__in=series, status__in=["ready", "deleted"],
    ).select_related("catalog_product__series").order_by("-observed_at", "-source_product_id")
    for binding in bindings:
        row = binding.catalog_product.series
        path = binding.source_snapshot.get("categoryPath")
        # Deletion envelopes can omit category details; keep the series visible
        # without guessing its domain or breaking the settings response.
        if not isinstance(path, list) or len(path) < 3 or any(
            not isinstance(part, dict) or type(part.get("id")) is not int
            or part.get("level") != level or not isinstance(part.get("name"), str)
            for level, part in enumerate(path[:3], 1)
        ):
            continue
        if row.pk not in paths and path[2]["id"] == row.source_category_id:
            paths[row.pk] = [{"id": part["id"], "name": part["name"], "level": part["level"]} for part in path[:3]]
    result = [{"seriesId": str(row.pk), "sourceCategoryId": row.source_category_id,
               "name": row.name, "categoryPath": paths.get(row.pk, [])} for row in series
              if include_non_purchasing or category_needs_purchaser(paths.get(row.pk, []))]
    return sorted(result, key=lambda row: (tuple(part["name"] for part in row["categoryPath"]), row["name"], row["seriesId"]))


def assignment_category_nodes(*, include_non_purchasing=False):
    """Return every synced category node that can receive a purchaser.

    ``ProductSeries`` intentionally remains the identity for the historical
    level-three rules.  The product archive's category path is the source of
    truth for parent nodes, so category renames and moves continue to follow
    the stable source category ID.
    """
    nodes = {}
    for row in assignment_categories(include_non_purchasing=include_non_purchasing):
        path = row.get("categoryPath") or []
        for part in path:
            if not isinstance(part, dict):
                continue
            category_id = part.get("id")
            level = part.get("level")
            name = part.get("name")
            if type(category_id) is not int or level not in (1, 2, 3) or not isinstance(name, str) or not name.strip():
                continue
            key = (level, category_id)
            node_path = [
                {"id": ancestor["id"], "name": ancestor["name"], "level": ancestor["level"]}
                for ancestor in path[:level]
                if isinstance(ancestor, dict) and type(ancestor.get("id")) is int
                and ancestor.get("level") in (1, 2, 3) and isinstance(ancestor.get("name"), str)
            ]
            nodes.setdefault(key, {
                "categoryId": category_id,
                "sourceCategoryId": category_id,
                "level": level,
                "sourceCategoryLevel": level,
                "name": name.strip(),
                "categoryPath": node_path,
                "productDomain": node_path[0]["name"] if node_path else "",
            })
    return sorted(
        nodes.values(),
        key=lambda row: (tuple(part["name"] for part in row["categoryPath"]), row["level"], row["categoryId"]),
    )


def non_purchasing_category_keys():
    return {
        (row["level"], row["categoryId"])
        for row in assignment_category_nodes(include_non_purchasing=True)
        if not category_needs_purchaser(row["categoryPath"])
    }
