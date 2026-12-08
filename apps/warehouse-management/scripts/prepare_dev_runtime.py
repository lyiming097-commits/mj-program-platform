#!/usr/bin/env python3
"""Generate a minimal local runtime for Auth, Portal, warehouse, procurement and product archive."""

from __future__ import annotations

import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from platform_runtime.app_registry import (  # noqa: E402
    ManifestError,
    NGINX_TEMPLATE_PATH,
    _atomic_write,
    _ensure_private_output_directory,
    _render_nginx,
    build_compose_overlay,
    build_runtime_registry,
    check_secret_permissions,
    discover_manifests,
)


APP_IDS = (
    "auth",
    "portal",
    "warehouse-management",
    "procurement-management",
    "product-archive",
)
OUTPUT_DIR = ROOT / "apps" / "warehouse-management" / ".runtime"
REGISTRY_MOUNT_SOURCE = "./apps/warehouse-management/.runtime"


def build_minimal_runtime(selected):
    compose = build_compose_overlay(
        selected,
        registry_mount_source=REGISTRY_MOUNT_SOURCE,
    )
    registry = build_runtime_registry(selected)
    template = (ROOT / NGINX_TEMPLATE_PATH).read_text(encoding="utf-8")
    nginx = _render_nginx(selected, template)
    return registry, compose, nginx


def write_runtime(registry, compose, nginx) -> None:
    _ensure_private_output_directory(OUTPUT_DIR)
    _atomic_write(
        OUTPUT_DIR / "apps-registry.json",
        json.dumps(registry, ensure_ascii=False, indent=2) + "\n",
    )
    _atomic_write(
        OUTPUT_DIR / "compose.apps.yaml",
        json.dumps(compose, ensure_ascii=False, indent=2) + "\n",
    )
    _atomic_write(OUTPUT_DIR / "nginx.conf", nginx)


def main() -> int:
    try:
        manifests_by_id = {
            manifest.app_id: manifest for manifest in discover_manifests(ROOT)
        }
        missing = [app_id for app_id in APP_IDS if app_id not in manifests_by_id]
        if missing:
            raise ManifestError(
                "Missing required App manifest(s): " + ", ".join(missing)
            )

        selected = [manifests_by_id[app_id] for app_id in APP_IDS]
        check_secret_permissions(ROOT, selected)
        write_runtime(*build_minimal_runtime(selected))
    except (ManifestError, OSError) as exc:
        print(f"warehouse dev runtime: {exc}", file=sys.stderr)
        return 1

    relative_output = OUTPUT_DIR.relative_to(ROOT)
    print(
        "Generated warehouse, procurement and product archive development runtime for "
        f"{', '.join(APP_IDS)} at {relative_output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
