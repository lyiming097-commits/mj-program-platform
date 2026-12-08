"""Catalog refresh orchestration; read endpoints remain side-effect free."""
from __future__ import annotations

import logging

from .product_archive_client import ProductCatalogError, fetch_product_catalog, refresh_product_catalog
from .archive_ownership import synchronize_archive_requirements
from ..versions.default_branches import initialize_archive_default_branches


logger = logging.getLogger(__name__)


def refresh_product_catalog_with_defaults() -> dict:
    meta = refresh_product_catalog(synchronize=synchronize_archive_requirements)
    # Pin the generation and keep all products, including inactive ones. The
    # automatic initializer is independent of the requesting user's read scope.
    snapshot = fetch_product_catalog(generation=meta["generation"])
    try:
        initialize_archive_default_branches(
            snapshot["items"], request_id=f"catalog-default-mains-{meta['generation']}",
        )
    except Exception as exc:
        logger.exception("产品目录默认主干初始化失败，目录缓存仍可读取")
        raise ProductCatalogError(
            "产品目录已刷新，但默认主干初始化失败，请重试",
            code="VERSION_DEFAULT_BRANCH_INITIALIZATION_FAILED",
        ) from exc
    return meta
