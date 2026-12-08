from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from django.db import transaction

from .models import PortalModule


class AppRegistryError(RuntimeError):
    pass


_sync_lock = threading.Lock()
_synced_revision = ""


def _registry_path() -> Path:
    raw_path = os.getenv("APP_REGISTRY_FILE", "").strip()
    if not raw_path:
        raise AppRegistryError("APP_REGISTRY_FILE is not configured")
    return Path(raw_path)


def load_app_registry() -> dict[str, Any]:
    path = _registry_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise AppRegistryError(f"App registry not found: {path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise AppRegistryError(f"Cannot read app registry: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schemaVersion") != 1:
        raise AppRegistryError("Unsupported app registry schema")
    revision = str(payload.get("revision") or "").strip()
    apps = payload.get("apps")
    if len(revision) != 64 or not isinstance(apps, list):
        raise AppRegistryError("App registry is incomplete")
    return payload


def sync_manifest_modules(*, force: bool = False) -> str:
    global _synced_revision

    payload = load_app_registry()
    revision = str(payload["revision"])
    visible_apps: list[dict[str, Any]] = []
    for raw_app in payload["apps"]:
        if not isinstance(raw_app, dict):
            raise AppRegistryError("App registry contains an invalid app")
        portal = raw_app.get("portal")
        if not isinstance(portal, dict) or not portal.get("visible"):
            continue
        visible_apps.append(raw_app)
    registered_ids = {str(app.get("id") or "").strip() for app in visible_apps}
    if "" in registered_ids:
        raise AppRegistryError("A registered portal app has no id")

    def database_is_current() -> bool:
        current = PortalModule.objects.filter(is_registered=True, manifest_revision=revision)
        return current.count() == len(registered_ids) and not current.exclude(module_id__in=registered_ids).exists()

    if (
        not force
        and _synced_revision == revision
        and database_is_current()
    ):
        return revision

    with _sync_lock:
        if (
            not force
            and _synced_revision == revision
            and database_is_current()
        ):
            return revision

        with transaction.atomic():
            existing_by_id = {
                module.module_id: module
                for module in PortalModule.objects.select_for_update().all()
            }
            for app in visible_apps:
                app_id = str(app["id"])
                portal = app["portal"]
                module = existing_by_id.get(app_id)
                created = module is None
                if module is None:
                    module = PortalModule(module_id=app_id)
                module.label = str(app.get("name") or app_id)[:100]
                module.description = str(app.get("description") or "")[:255]
                module.icon = str(app.get("icon") or "PanelsTopLeft")[:64]
                module.path = str(portal.get("path") or "")[:255]
                module.status = str(app.get("status") or PortalModule.STATUS_DISABLED)[:16]
                module.sort_order = int(app.get("order") or 0)
                module.is_registered = True
                module.manifest_revision = revision
                module.save(force_insert=created)

            PortalModule.objects.exclude(module_id__in=registered_ids).update(
                is_registered=False,
                manifest_revision=revision,
            )
        _synced_revision = revision
        return revision
