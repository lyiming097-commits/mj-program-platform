#!/usr/bin/env python3
"""Print frontend preview routes from the authoritative App manifests."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from platform_runtime.app_registry import discover_manifests
from platform_runtime.frontend_preview import load_pending_apps, load_standalone_apps


root = Path(__file__).resolve().parents[1]
apps = []
pending = load_pending_apps(root)
for manifest in discover_manifests(root):
    app = manifest.data
    frontend_routes = [
        {"path": route["path"], "exact": bool(route["exact"])}
        for route in app["routes"]
        if route["target"].endswith("-frontend")
    ]
    if not frontend_routes:
        continue
    bases = [
        route["path"]
        for route in frontend_routes
        if not route["exact"] and route["path"] != "/assets/"
    ]
    base = min(bases, key=len) if bases else frontend_routes[0]["path"]
    apps.append({
        "id": app["id"],
        "name": app["name"],
        "base": base,
        "routes": frontend_routes,
        "directory": str(manifest.path.parent / "frontend"),
        "pendingModule": ({"id": app['id'], "label": app['name'], "description": app['description'],
                           "icon": app['icon'], "path": app['portal']['path'], "status": app['status']}
                          if app['id'] in pending and app['portal']['path'] else None),
    })

for app in load_standalone_apps(root):
    if any(existing['id'] == app['id'] for existing in apps):
        raise ValueError(f'Duplicate frontend preview App ID: {app["id"]}')
    apps.append(app)

print(json.dumps(apps, ensure_ascii=False))
