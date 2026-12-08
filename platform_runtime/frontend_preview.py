"""Opt-in gateway routing for the local frontend preview service."""

from __future__ import annotations

import ipaddress
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from .app_registry import ManifestError


CONFIG_PATH = Path('.runtime/frontend-preview.json')


def load_pending_apps(root: Path) -> set[str]:
    """Apps whose backend is installed while their frontend awaits review."""
    path = root / CONFIG_PATH
    if not path.exists():
        return set()
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        values = config.get('pendingApps', [])
        if not isinstance(values, list) or any(
            not isinstance(value, str) or not re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', value)
            for value in values
        ) or len(set(values)) != len(values):
            raise ValueError('pendingApps must contain unique App IDs')
        if values and not load_preview_origin(root):
            raise ValueError('pending Apps require a frontend preview origin')
        return set(values)
    except (ValueError, TypeError, AttributeError, OSError) as exc:
        raise ManifestError(f'Invalid frontend preview configuration: {path}: {exc}') from exc


def load_standalone_apps(root: Path) -> list[dict]:
    """Opt-in standalone frontends; business APIs remain on their existing server."""
    path = root / CONFIG_PATH
    if not path.exists():
        return []
    try:
        values = json.loads(path.read_text(encoding='utf-8')).get('standaloneApps', [])
        if not isinstance(values, list):
            raise ValueError('standaloneApps must be a list')
        apps, ids = [], set()
        for row in values:
            app_id, name = row['id'], row['name']
            if (not isinstance(app_id, str) or not re.fullmatch(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', app_id)
                    or app_id in ids or not isinstance(name, str) or not name.strip()):
                raise ValueError('standalone Apps require unique IDs and nonempty names')
            directory = Path(row['directory'])
            if not directory.is_absolute() or not (directory / 'package.json').is_file():
                raise ValueError('standalone frontend directory must be an absolute package directory')
            origin = row['apiOrigin']
            parsed = urlsplit(origin)
            address = ipaddress.ip_address(parsed.hostname)
            if (parsed.scheme != 'http' or not address.is_loopback or address.version != 4
                    or not parsed.port or parsed.username or parsed.password or parsed.path
                    or parsed.query or parsed.fragment or origin != f'http://{address}:{parsed.port}'):
                raise ValueError('standalone API must use a loopback IPv4 HTTP origin')
            base = f'/__preview/apps/{app_id}/'
            apps.append({'id': app_id, 'name': name, 'base': base,
                         'directory': str(directory.resolve()), 'apiOrigin': origin,
                         'routes': [{'path': base, 'exact': False}], 'pendingModule': None})
            ids.add(app_id)
        return apps
    except (ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        raise ManifestError(f'Invalid standalone preview configuration: {path}: {exc}') from exc


def load_preview_origin(root: Path) -> str | None:
    path = root / CONFIG_PATH
    if not path.exists():
        return None
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        origin = config['origin']
        parsed = urlsplit(origin)
        address = ipaddress.ip_address(parsed.hostname)
        if (parsed.scheme != 'http' or not (address.is_private or address.is_loopback)
                or address.version != 4 or not parsed.port or parsed.username or parsed.password
                or parsed.path or parsed.query or parsed.fragment
                or origin != f'http://{address}:{parsed.port}'):
            raise ValueError('expected a private IPv4 HTTP origin with a port')
        return origin
    except (ValueError, TypeError, KeyError, OSError) as exc:
        raise ManifestError(f'Invalid frontend preview configuration: {path}: {exc}') from exc


def render_preview_gateway(origin: str) -> tuple[str, str]:
    maps = '''    # This cookie selects frontend code only; it never grants API access.
    map $cookie_mj_frontend_preview $platform_frontend_preview_enabled {
        default 0;
        workspace 1;
    }
'''
    routes = f'''        set $platform_frontend_preview_url {origin};

        location = /__preview {{
            absolute_redirect off;
            return 302 /__preview/;
        }}

        # Keep an escape route available even when the development service is stopped.
        location = /__preview/exit {{
            absolute_redirect off;
            add_header Set-Cookie "mj_frontend_preview=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Strict" always;
            add_header Cache-Control "no-store" always;
            return 302 /;
        }}

        location /__preview/ {{
            proxy_buffering off;
            proxy_pass $platform_frontend_preview_url;
        }}

        location = /__preview/authorize {{
            internal;
            proxy_pass $platform_frontend_preview_url/__preview/authorize;
            proxy_pass_request_body off;
            proxy_set_header Content-Length "";
        }}

        location @platform_frontend_preview {{
            proxy_buffering off;
            proxy_pass $platform_frontend_preview_url;
        }}'''
    return maps, routes
