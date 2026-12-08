from __future__ import annotations

import argparse
import copy
import hashlib
import ipaddress
import json
import os
import re
import secrets as secrets_module
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from .post_commit import report_post_commit_warning
from .strict_json import DuplicateJsonKeyError, loads_without_duplicate_keys

if os.name == "nt":
    from .windows_security import WindowsAclError, check_private_acl, secure_private_path
else:
    class WindowsAclError(OSError):
        pass

    def secure_private_path(_path: Path) -> None:
        raise WindowsAclError("Windows ACL operations are unavailable on this platform")

    def check_private_acl(_path: Path) -> None:
        raise WindowsAclError("Windows ACL operations are unavailable on this platform")


APP_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
SERVICE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,127}$")
SECRET_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
COMPOSE_RESOURCE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
ROUTE_PATH_RE = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*$")
STATUS_VALUES = {"active", "planned", "disabled"}
TEMPLATE_VALUES = {"backend", "frontend", "postgres"}
SENSITIVE_ENV_SUFFIXES = ("_SECRET", "_PASSWORD", "_KEY", "_TOKEN", "_CREDENTIAL")
RATE_LIMIT_ZONES = {"auth_login_limit", "admin_login_limit"}
# Nginx uses 0 to disable request body size checking for an explicit App route.
CLIENT_MAX_BODY_SIZE_RE = re.compile(r"^(?:0|[1-9][0-9]*[kKmMgG]?)$")
RESERVED_ROUTE_PREFIXES = ("/api/internal", "/admin", "/static/admin", "/healthz")
RESERVED_ROUTE_PATHS = {"/api/"}
PLATFORM_EXACT_ROUTE_OWNERS = {
    "/api/health/live": "auth",
    "/api/health/ready": "auth",
}
REMOVED_MANIFEST_FIELDS = {"permissions", "portalAccess", "systemAdminCapability"}
REMOVED_ROUTE_FIELDS = {"access", "redirectOnDenied", "portalAccess", "systemAdminCapability"}
MANIFEST_FIELDS = {
    "schemaVersion", "id", "name", "description", "icon", "status", "order",
    "portal", "auth", "gatewayNetworks", "routes", "secrets", "compose",
}
PORTAL_FIELDS = {"visible", "path"}
AUTH_FIELDS = {"internalService"}
INTERNAL_SERVICE_FIELDS = {"name", "service", "additionalServices", "secretId", "file", "generateBytes", "required"}
ROUTE_FIELDS = {
    "path", "exact", "target", "port", "rateLimit", "burst", "nodelay",
    "clientMaxBodySize", "proxyRequestBuffering",
}
SECRET_FIELDS = {"id", "file", "required", "generateBytes", "mounts"}
SECRET_MOUNT_FIELDS = {"service", "env"}
COMPOSE_FIELDS = {"services", "networks", "volumes"}
SHARED_NETWORKS = {"mj_services"}
ROOT_SERVICES = {"gateway", "redis"}
ROOT_NETWORKS = {"mj_services"}
ROOT_VOLUMES = {"redis_data"}
ROOT_CONTAINER_NAMES = {"mj_gateway", "mj_redis"}
ROOT_EXPLICIT_RESOURCE_NAMES = {
    ("networks", "mj_program_services"),
    ("volumes", "mj_program_redis_data"),
}
ROOT_IMAGE_REFERENCES = {
    "${NGINX_IMAGE:-docker.m.daocloud.io/library/nginx:1.27-alpine}",
    "${REDIS_IMAGE:-docker.m.daocloud.io/library/redis:7.4-alpine}",
    "docker.m.daocloud.io/library/nginx:1.27-alpine",
    "docker.m.daocloud.io/library/redis:7.4-alpine",
}
APP_NETWORK_POOL = ipaddress.IPv4Network("198.19.0.0/16")
APP_NETWORK_PREFIX_LENGTH = 24
APP_NETWORK_RESERVED_SUBNETS = frozenset({ipaddress.IPv4Network("198.19.255.0/24")})
LEGACY_AUTO_IPAM_NETWORKS = {
    "auth": {"auth_edge_net", "auth_db_net"},
    "cable-mall": {"cable_mall_edge_net", "cable_mall_db_net"},
    "crm": {"crm_edge_net", "crm_db_net"},
    "portal": {"portal_edge_net", "portal_db_net"},
    "product-archive": {"product_archive_edge_net", "product_archive_db_net"},
}
SERVICE_FIELDS = {
    "x-platform-template",
    "build",
    "cap_add",
    "cap_drop",
    "command",
    "container_name",
    "depends_on",
    "entrypoint",
    "environment",
    "healthcheck",
    "image",
    "init",
    "labels",
    "logging",
    "networks",
    "platform",
    "pull_policy",
    "read_only",
    "restart",
    "security_opt",
    "shm_size",
    "stdin_open",
    "stop_grace_period",
    "stop_signal",
    "tmpfs",
    "tty",
    "ulimits",
    "user",
    "volumes",
    "working_dir",
}
BUILD_FIELDS = {"context", "dockerfile", "args"}
NETWORK_FIELDS = {"name", "internal", "ipam"}
IPAM_FIELDS = {"driver", "config"}
IPAM_CONFIG_FIELDS = {"subnet", "gateway"}
ALLOWED_CAPABILITIES = {"DAC_OVERRIDE", "SETGID", "SETUID"}
ALLOWED_SECURITY_OPTIONS = {"no-new-privileges:true"}
FORBIDDEN_SERVICE_FIELDS = {
    "configs", "devices", "external_links", "extra_hosts", "ipc", "links",
    "network_mode", "pid", "ports", "privileged", "profiles", "secrets", "uts",
    "volumes_from",
}

RUNTIME_REGISTRY_PATH = Path(".runtime/apps-registry.json")
RUNTIME_COMPOSE_PATH = Path(".runtime/compose.apps.yaml")
RUNTIME_NGINX_PATH = Path(".runtime/nginx.conf")
NGINX_TEMPLATE_PATH = Path("docker/gateway/nginx.conf")


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class LoadedManifest:
    path: Path
    data: dict[str, Any]

    @property
    def app_id(self) -> str:
        return self.data["id"]


def _require_dict(value: Any, context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ManifestError(f"{context} must be an object")
    return value


def _require_list(value: Any, context: str) -> list[Any]:
    if not isinstance(value, list):
        raise ManifestError(f"{context} must be a list")
    return value


def _require_string(value: Any, context: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ManifestError(f"{context} must be a string")
    normalized = value.strip()
    if not normalized and not allow_empty:
        raise ManifestError(f"{context} is required")
    return normalized


def _require_bool(value: Any, context: str) -> bool:
    if not isinstance(value, bool):
        raise ManifestError(f"{context} must be a boolean")
    return value


def _require_int(value: Any, context: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ManifestError(f"{context} must be an integer")
    return value


def _reject_unknown_fields(value: dict[str, Any], allowed: set[str], context: str) -> None:
    unknown = sorted(set(value).difference(allowed))
    if unknown:
        raise ManifestError(f"{context} has unknown field(s): {', '.join(unknown)}")


def _service_network_names(service: dict[str, Any], context: str) -> set[str]:
    raw_networks = service.get("networks", [])
    if isinstance(raw_networks, list):
        values = raw_networks
    elif isinstance(raw_networks, dict):
        unsupported_attachments = [
            name
            for name, attachment in raw_networks.items()
            if attachment not in (None, {})
        ]
        if unsupported_attachments:
            raise ManifestError(
                f"{context}.networks may not set aliases, static addresses or attachment options: "
                + ", ".join(sorted(unsupported_attachments))
            )
        values = list(raw_networks)
    else:
        raise ManifestError(f"{context}.networks must be a list or object")
    names = {_require_string(value, f"{context}.networks[]") for value in values}
    if len(names) != len(values):
        raise ManifestError(f"{context}.networks contains duplicates")
    return names


def _validate_network_definition(value: Any, context: str) -> dict[str, Any]:
    network = dict(_require_dict(value, context))
    _reject_unknown_fields(network, NETWORK_FIELDS, context)
    if "name" in network:
        network["name"] = _require_string(network["name"], f"{context}.name")
    if "internal" in network:
        network["internal"] = _require_bool(network["internal"], f"{context}.internal")
    raw_ipam = network.get("ipam")
    if raw_ipam is None:
        return network

    ipam = dict(_require_dict(raw_ipam, f"{context}.ipam"))
    _reject_unknown_fields(ipam, IPAM_FIELDS, f"{context}.ipam")
    driver = _require_string(ipam.get("driver", "default"), f"{context}.ipam.driver")
    if driver != "default":
        raise ManifestError(f"{context}.ipam.driver must be 'default'")
    ipam["driver"] = driver
    configs = _require_list(ipam.get("config"), f"{context}.ipam.config")
    if len(configs) != 1:
        raise ManifestError(f"{context}.ipam.config must contain exactly one IPv4 subnet")

    config = dict(_require_dict(configs[0], f"{context}.ipam.config[0]"))
    _reject_unknown_fields(config, IPAM_CONFIG_FIELDS, f"{context}.ipam.config[0]")
    raw_subnet = _require_string(config.get("subnet"), f"{context}.ipam.config[0].subnet")
    try:
        subnet = ipaddress.ip_network(raw_subnet, strict=True)
    except ValueError as exc:
        raise ManifestError(f"{context}.ipam.config[0].subnet is invalid: {raw_subnet!r}") from exc
    if not isinstance(subnet, ipaddress.IPv4Network):
        raise ManifestError(f"{context}.ipam.config[0].subnet must be IPv4")
    if subnet.prefixlen != APP_NETWORK_PREFIX_LENGTH or not subnet.subnet_of(APP_NETWORK_POOL):
        raise ManifestError(
            f"{context}.ipam.config[0].subnet must be a /{APP_NETWORK_PREFIX_LENGTH} "
            f"inside the reserved App pool {APP_NETWORK_POOL}"
        )

    raw_gateway = _require_string(config.get("gateway"), f"{context}.ipam.config[0].gateway")
    try:
        gateway = ipaddress.ip_address(raw_gateway)
    except ValueError as exc:
        raise ManifestError(f"{context}.ipam.config[0].gateway is invalid: {raw_gateway!r}") from exc
    if not isinstance(gateway, ipaddress.IPv4Address) or gateway not in subnet:
        raise ManifestError(f"{context}.ipam.config[0].gateway must belong to {subnet}")
    if gateway in {subnet.network_address, subnet.broadcast_address}:
        raise ManifestError(f"{context}.ipam.config[0].gateway cannot be the network or broadcast address")

    config["subnet"] = str(subnet)
    config["gateway"] = str(gateway)
    ipam["config"] = [config]
    network["ipam"] = ipam
    return network


def _network_ipv4_subnets(network: dict[str, Any]) -> list[ipaddress.IPv4Network]:
    ipam = network.get("ipam")
    if not isinstance(ipam, dict):
        return []
    configs = ipam.get("config")
    if not isinstance(configs, list):
        return []
    return [
        ipaddress.IPv4Network(config["subnet"])
        for config in configs
        if isinstance(config, dict) and isinstance(config.get("subnet"), str)
    ]


def _resolve_repo_path(root: Path, raw_path: str, context: str) -> Path:
    candidate = Path(raw_path)
    if candidate.is_absolute():
        raise ManifestError(f"{context} must be relative to the repository")
    resolved = (root / candidate).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ManifestError(f"{context} must stay inside the repository") from exc
    return resolved


def _secret_name(app_id: str, secret_id: str) -> str:
    return f"{app_id}_{secret_id}".replace("-", "_")


def _secret_file_path(app_id: str, secret: dict[str, Any]) -> Path:
    file_name = str(secret.get("file") or f"{secret['id']}.secret").strip()
    if Path(file_name).name != file_name or file_name in {".", ".."}:
        raise ManifestError(f"{app_id}.secrets.{secret['id']}.file must be a file name")
    return Path("secrets/apps") / app_id / file_name


def _internal_auth_secret(app: dict[str, Any]) -> dict[str, Any] | None:
    auth = app.get("auth")
    if auth is None:
        return None
    auth = _require_dict(auth, f"{app['id']}.auth")
    internal_service = auth.get("internalService")
    if internal_service is None:
        return None
    service = dict(_require_dict(internal_service, f"{app['id']}.auth.internalService"))
    service.setdefault("secretId", "auth-introspection")
    service.setdefault("file", "auth-introspection.secret")
    service.setdefault("generateBytes", 48)
    service.setdefault("required", True)
    return service


def _validate_manifest(raw: dict[str, Any], path: Path) -> dict[str, Any]:
    app = dict(raw)
    if app.get("schemaVersion") != 1:
        raise ManifestError(f"{path}: schemaVersion must be 1")
    removed_fields = sorted(REMOVED_MANIFEST_FIELDS.intersection(app))
    if removed_fields:
        raise ManifestError(
            f"{path}: removed manifest field(s) {', '.join(removed_fields)}; "
            "gateway routes are public and each app enforces its own permissions"
        )
    _reject_unknown_fields(app, MANIFEST_FIELDS, str(path))

    app_id = _require_string(app.get("id"), f"{path}.id").lower()
    if not APP_ID_RE.fullmatch(app_id):
        raise ManifestError(f"{path}: invalid app id {app_id!r}")
    if path.parent.name != app_id:
        raise ManifestError(f"{path}: app id must match directory name {path.parent.name!r}")
    app["id"] = app_id
    app["name"] = _require_string(app.get("name"), f"{app_id}.name")
    app["description"] = _require_string(app.get("description", ""), f"{app_id}.description", allow_empty=True)
    app["icon"] = _require_string(app.get("icon", "PanelsTopLeft"), f"{app_id}.icon")
    app["status"] = _require_string(app.get("status", "active"), f"{app_id}.status").lower()
    if app["status"] not in STATUS_VALUES:
        raise ManifestError(f"{app_id}.status must be one of {sorted(STATUS_VALUES)}")
    app["order"] = _require_int(app.get("order", 0), f"{app_id}.order")

    portal = dict(_require_dict(app.get("portal", {}), f"{app_id}.portal"))
    _reject_unknown_fields(portal, PORTAL_FIELDS, f"{app_id}.portal")
    portal["visible"] = _require_bool(portal.get("visible", False), f"{app_id}.portal.visible")
    portal["path"] = _require_string(portal.get("path", ""), f"{app_id}.portal.path", allow_empty=True)
    if portal["path"] and (not ROUTE_PATH_RE.fullmatch(portal["path"]) or portal["path"].startswith("//")):
        raise ManifestError(f"{app_id}.portal.path is invalid")
    if portal["visible"] and not portal["path"]:
        raise ManifestError(f"{app_id}.portal.path is required when the app is visible")
    app["portal"] = portal

    if app.get("auth") is not None:
        auth_declaration = dict(_require_dict(app["auth"], f"{app_id}.auth"))
        _reject_unknown_fields(auth_declaration, AUTH_FIELDS, f"{app_id}.auth")
        if auth_declaration.get("internalService") is not None:
            raw_internal_service = _require_dict(
                auth_declaration["internalService"],
                f"{app_id}.auth.internalService",
            )
            _reject_unknown_fields(
                raw_internal_service,
                INTERNAL_SERVICE_FIELDS,
                f"{app_id}.auth.internalService",
            )
        app["auth"] = auth_declaration

    compose = dict(_require_dict(app.get("compose"), f"{app_id}.compose"))
    _reject_unknown_fields(compose, COMPOSE_FIELDS, f"{app_id}.compose")
    services = dict(_require_dict(compose.get("services"), f"{app_id}.compose.services"))
    if not services:
        raise ManifestError(f"{app_id}.compose.services cannot be empty")
    for service_name, raw_service in services.items():
        if not SERVICE_NAME_RE.fullmatch(service_name):
            raise ManifestError(f"{app_id}: invalid Compose service name {service_name!r}")
        service = _require_dict(raw_service, f"{app_id}.compose.services.{service_name}")
        _reject_unknown_fields(
            service,
            SERVICE_FIELDS | FORBIDDEN_SERVICE_FIELDS,
            f"{app_id}.compose.services.{service_name}",
        )
        forbidden_fields = sorted(FORBIDDEN_SERVICE_FIELDS.intersection(service))
        if forbidden_fields:
            raise ManifestError(
                f"{app_id}.{service_name}: forbidden Compose field(s): {', '.join(forbidden_fields)}"
            )
        template = service.get("x-platform-template")
        if template is not None and template not in TEMPLATE_VALUES:
            raise ManifestError(f"{app_id}.{service_name}: unknown platform template {template!r}")
        environment = service.get("environment", {})
        if environment is not None:
            environment = _require_dict(environment, f"{app_id}.compose.services.{service_name}.environment")
            plaintext_keys = [
                key
                for key in environment
                if str(key).endswith(SENSITIVE_ENV_SUFFIXES) and not str(key).endswith("_FILE")
            ]
            if plaintext_keys:
                raise ManifestError(
                    f"{app_id}.{service_name}: sensitive environment keys must use manifest secrets: "
                    + ", ".join(sorted(plaintext_keys))
                )
        cap_add = service.get("cap_add", [])
        if cap_add is not None:
            cap_add = _require_list(cap_add, f"{app_id}.compose.services.{service_name}.cap_add")
            unsupported_capabilities = sorted(
                {
                    _require_string(value, f"{app_id}.{service_name}.cap_add[]").upper()
                    for value in cap_add
                }.difference(ALLOWED_CAPABILITIES)
            )
            if unsupported_capabilities:
                raise ManifestError(
                    f"{app_id}.{service_name}: unsupported Linux capability additions: "
                    + ", ".join(unsupported_capabilities)
                )
        cap_drop = service.get("cap_drop", [])
        if cap_drop is not None:
            cap_drop = _require_list(cap_drop, f"{app_id}.compose.services.{service_name}.cap_drop")
            unsupported_drops = sorted(
                {
                    _require_string(value, f"{app_id}.{service_name}.cap_drop[]").upper()
                    for value in cap_drop
                }.difference({"ALL"})
            )
            if unsupported_drops:
                raise ManifestError(
                    f"{app_id}.{service_name}: unsupported Linux capability drops: "
                    + ", ".join(unsupported_drops)
                )
        security_options = service.get("security_opt", [])
        if security_options is not None:
            security_options = _require_list(
                security_options,
                f"{app_id}.compose.services.{service_name}.security_opt",
            )
            unsupported_options = sorted(
                {
                    _require_string(value, f"{app_id}.{service_name}.security_opt[]")
                    for value in security_options
                }.difference(ALLOWED_SECURITY_OPTIONS)
            )
            if unsupported_options:
                raise ManifestError(
                    f"{app_id}.{service_name}: unsupported security_opt values: "
                    + ", ".join(unsupported_options)
                )
    compose["services"] = services
    for section in ("networks", "volumes"):
        compose[section] = dict(_require_dict(compose.get(section, {}), f"{app_id}.compose.{section}"))
        invalid_names = [name for name in compose[section] if not COMPOSE_RESOURCE_RE.fullmatch(str(name))]
        if invalid_names:
            raise ManifestError(f"{app_id}.compose.{section} has invalid name(s): {', '.join(invalid_names)}")
        reserved_names = ROOT_NETWORKS if section == "networks" else ROOT_VOLUMES
        conflicts = sorted(set(compose[section]).intersection(reserved_names))
        if conflicts:
            raise ManifestError(
                f"{app_id}.compose.{section} uses platform-reserved name(s): {', '.join(conflicts)}"
            )
    for volume_name, raw_volume in compose["volumes"].items():
        volume = _require_dict(raw_volume, f"{app_id}.compose.volumes.{volume_name}")
        if volume:
            raise ManifestError(
                f"{app_id}.compose.volumes.{volume_name} must be an App-owned managed volume; "
                "external volumes and custom drivers are forbidden"
            )
    compose["networks"] = {
        network_name: _validate_network_definition(
            network,
            f"{app_id}.compose.networks.{network_name}",
        )
        for network_name, network in compose["networks"].items()
    }
    networks_without_ipam = {
        network_name
        for network_name, network in compose["networks"].items()
        if "ipam" not in network
    }
    unsupported_automatic_networks = networks_without_ipam.difference(
        LEGACY_AUTO_IPAM_NETWORKS.get(app_id, set())
    )
    if unsupported_automatic_networks:
        raise ManifestError(
            f"{app_id}.compose.networks must declare explicit IPAM from {APP_NETWORK_POOL}: "
            + ", ".join(sorted(unsupported_automatic_networks))
        )
    app["compose"] = compose

    gateway_networks = []
    for network_name in _require_list(app.get("gatewayNetworks", []), f"{app_id}.gatewayNetworks"):
        network_name = _require_string(network_name, f"{app_id}.gatewayNetworks[]")
        if network_name not in compose["networks"]:
            raise ManifestError(f"{app_id}: gateway network {network_name!r} is not declared by the app")
        gateway_networks.append(network_name)
    if len(set(gateway_networks)) != len(gateway_networks):
        raise ManifestError(f"{app_id}.gatewayNetworks contains duplicates")
    app["gatewayNetworks"] = gateway_networks

    app_directory = path.parent
    repository_root = path.parents[2]
    for required_directory in (app_directory / "backend", app_directory / "frontend"):
        if not required_directory.is_dir():
            raise ManifestError(f"{path}: required directory is missing: {required_directory.relative_to(repository_root)}")

    template_counts = {"backend": 0, "frontend": 0, "postgres": 0}
    declared_networks = set(compose["networks"])
    declared_volumes = set(compose["volumes"])
    service_networks: dict[str, set[str]] = {}
    for service_name, service in services.items():
        template = service.get("x-platform-template")
        if template in template_counts:
            template_counts[template] += 1
        networks = _service_network_names(service, f"{app_id}.compose.services.{service_name}")
        unknown_networks = sorted(networks.difference(declared_networks | SHARED_NETWORKS))
        if unknown_networks:
            raise ManifestError(
                f"{app_id}.{service_name} uses undeclared network(s): {', '.join(unknown_networks)}"
            )
        service_networks[service_name] = networks

        raw_volumes = service.get("volumes", [])
        if not isinstance(raw_volumes, list):
            raise ManifestError(f"{app_id}.{service_name}.volumes must be a list")
        for volume_index, raw_volume in enumerate(raw_volumes):
            context = f"{app_id}.{service_name}.volumes[{volume_index}]"
            if not isinstance(raw_volume, str):
                raise ManifestError(f"{context} must use short named-volume syntax")
            source, separator, _target = raw_volume.partition(":")
            if not separator:
                raise ManifestError(f"{context} must declare an app-owned named volume")
            if source.startswith((".", "/")) or source not in declared_volumes:
                raise ManifestError(f"{context} must use a volume declared by {app_id}")

        build = service.get("build")
        if template == "postgres" and (build is not None or service.get("image") is not None):
            raise ManifestError(
                f"{app_id}.{service_name}: postgres template image and build are platform-managed"
            )
        if template in {"backend", "frontend"} and not isinstance(build, dict):
            raise ManifestError(f"{app_id}.{service_name}.build must be an object")
        if isinstance(build, dict):
            build = dict(build)
            _reject_unknown_fields(build, BUILD_FIELDS, f"{app_id}.{service_name}.build")
            raw_build_args = _require_dict(build.get("args", {}), f"{app_id}.{service_name}.build.args")
            for argument_name, argument_value in raw_build_args.items():
                if not re.fullmatch(r"[A-Z][A-Z0-9_]*", str(argument_name)):
                    raise ManifestError(f"{app_id}.{service_name}.build.args has invalid name {argument_name!r}")
                if not isinstance(argument_value, str):
                    raise ManifestError(
                        f"{app_id}.{service_name}.build.args.{argument_name} must be a string"
                    )
            context_value = _require_string(build.get("context", "."), f"{app_id}.{service_name}.build.context")
            dockerfile_value = _require_string(
                build.get("dockerfile", "Dockerfile"),
                f"{app_id}.{service_name}.build.dockerfile",
            )
            context_path = _resolve_repo_path(repository_root, context_value, f"{app_id}.{service_name}.build.context")
            dockerfile_path = _resolve_repo_path(
                context_path,
                dockerfile_value,
                f"{app_id}.{service_name}.build.dockerfile",
            )
            if not context_path.is_dir():
                raise ManifestError(f"{app_id}.{service_name}.build.context does not exist")
            if not dockerfile_path.is_file():
                raise ManifestError(f"{app_id}.{service_name}.build.dockerfile does not exist")
            try:
                dockerfile_path.relative_to(app_directory.resolve())
            except ValueError as exc:
                raise ManifestError(f"{app_id}.{service_name}.build.dockerfile must belong to the app") from exc

    for template in ("backend", "frontend"):
        if template_counts[template] == 0:
            raise ManifestError(f"{app_id} must declare at least one {template} service")

    routes: list[dict[str, Any]] = []
    route_keys: set[str] = set()
    for index, raw_route in enumerate(_require_list(app.get("routes", []), f"{app_id}.routes")):
        route = dict(_require_dict(raw_route, f"{app_id}.routes[{index}]"))
        removed_route_fields = sorted(REMOVED_ROUTE_FIELDS.intersection(route))
        if removed_route_fields:
            raise ManifestError(
                f"{app_id}.routes[{index}] uses removed field(s) {', '.join(removed_route_fields)}; "
                "the target app must enforce access itself"
            )
        _reject_unknown_fields(route, ROUTE_FIELDS, f"{app_id}.routes[{index}]")
        route_path = _require_string(route.get("path"), f"{app_id}.routes[{index}].path")
        if not ROUTE_PATH_RE.fullmatch(route_path) or route_path.startswith("//"):
            raise ManifestError(f"{app_id}.routes[{index}].path is invalid")
        if route_path in RESERVED_ROUTE_PATHS or any(
            route_path == prefix or route_path.startswith(f"{prefix}/")
            for prefix in RESERVED_ROUTE_PREFIXES
        ):
            raise ManifestError(f"{app_id}.routes[{index}].path is reserved by the platform")
        exact = _require_bool(route.get("exact", False), f"{app_id}.routes[{index}].exact")
        reserved_exact_owner = PLATFORM_EXACT_ROUTE_OWNERS.get(route_path)
        if reserved_exact_owner is not None and app_id != reserved_exact_owner:
            raise ManifestError(
                f"{app_id}.routes[{index}].path is reserved for {reserved_exact_owner}"
            )
        if not exact and route_path != "/" and not route_path.endswith("/"):
            raise ManifestError(f"{app_id}.routes[{index}].path must end with / when exact is false")
        if route_path in route_keys:
            raise ManifestError(f"{app_id}: duplicate route path {route_path!r}")
        route_keys.add(route_path)
        target = _require_string(route.get("target"), f"{app_id}.routes[{index}].target")
        if target not in services:
            raise ManifestError(f"{app_id}: route target {target!r} is not an app service")
        if not service_networks[target].intersection(gateway_networks):
            raise ManifestError(
                f"{app_id}: route target {target!r} does not share a declared gateway network"
            )
        port = _require_int(route.get("port", 80), f"{app_id}.routes[{index}].port")
        if not 1 <= port <= 65535:
            raise ManifestError(f"{app_id}.routes[{index}].port is invalid")
        rate_limit = _require_string(
            route.get("rateLimit", ""),
            f"{app_id}.routes[{index}].rateLimit",
            allow_empty=True,
        )
        if rate_limit and rate_limit not in RATE_LIMIT_ZONES:
            raise ManifestError(
                f"{app_id}.routes[{index}].rateLimit must be one of {sorted(RATE_LIMIT_ZONES)}"
            )
        burst = _require_int(route.get("burst", 0), f"{app_id}.routes[{index}].burst")
        if burst < 0:
            raise ManifestError(f"{app_id}.routes[{index}].burst must be greater than or equal to 0")
        if burst and not rate_limit:
            raise ManifestError(f"{app_id}.routes[{index}].burst requires rateLimit")
        nodelay = _require_bool(route.get("nodelay", True), f"{app_id}.routes[{index}].nodelay")
        if "nodelay" in route and not rate_limit:
            raise ManifestError(f"{app_id}.routes[{index}].nodelay requires rateLimit")
        client_max_body_size = _require_string(
            route.get("clientMaxBodySize", ""),
            f"{app_id}.routes[{index}].clientMaxBodySize",
            allow_empty=True,
        )
        if client_max_body_size and not CLIENT_MAX_BODY_SIZE_RE.fullmatch(client_max_body_size):
            raise ManifestError(f"{app_id}.routes[{index}].clientMaxBodySize is invalid")
        proxy_request_buffering = _require_bool(
            route.get("proxyRequestBuffering", True),
            f"{app_id}.routes[{index}].proxyRequestBuffering",
        )
        routes.append(
            {
                "path": route_path,
                "exact": exact,
                "target": target,
                "port": port,
                "rateLimit": rate_limit,
                "burst": burst,
                "nodelay": nodelay,
                "clientMaxBodySize": client_max_body_size,
                "proxyRequestBuffering": proxy_request_buffering,
            }
        )
    app["routes"] = routes
    if portal["visible"] and not any(
        (route["exact"] and route["path"] == portal["path"])
        or (not route["exact"] and portal["path"].startswith(route["path"]))
        for route in routes
    ):
        raise ManifestError(f"{app_id}.portal.path must be served by one of the app routes")

    normalized_secrets: list[dict[str, Any]] = []
    secret_ids: set[str] = set()
    secret_files: set[Path] = set()
    secret_mount_keys: set[tuple[str, str]] = set()
    for index, raw_secret in enumerate(_require_list(app.get("secrets", []), f"{app_id}.secrets")):
        secret = dict(_require_dict(raw_secret, f"{app_id}.secrets[{index}]"))
        _reject_unknown_fields(secret, SECRET_FIELDS, f"{app_id}.secrets[{index}]")
        secret_id = _require_string(secret.get("id"), f"{app_id}.secrets[{index}].id").lower()
        if not SECRET_ID_RE.fullmatch(secret_id) or secret_id in secret_ids:
            raise ManifestError(f"{app_id}: invalid or duplicate secret id {secret_id!r}")
        secret_ids.add(secret_id)
        secret["id"] = secret_id
        secret["required"] = _require_bool(secret.get("required", True), f"{app_id}.secrets[{index}].required")
        secret["generateBytes"] = _require_int(
            secret.get("generateBytes", 0),
            f"{app_id}.secrets[{index}].generateBytes",
        )
        if secret["generateBytes"] < 0:
            raise ManifestError(f"{app_id}.{secret_id}.generateBytes must be greater than or equal to 0")
        if secret["required"] and secret["generateBytes"] < 16:
            raise ManifestError(f"{app_id}.{secret_id}: required secrets need generateBytes >= 16")
        mounts: list[dict[str, str]] = []
        for mount_index, raw_mount in enumerate(_require_list(secret.get("mounts", []), f"{app_id}.{secret_id}.mounts")):
            mount = _require_dict(raw_mount, f"{app_id}.{secret_id}.mounts[{mount_index}]")
            _reject_unknown_fields(mount, SECRET_MOUNT_FIELDS, f"{app_id}.{secret_id}.mounts[{mount_index}]")
            service_name = _require_string(mount.get("service"), f"{app_id}.{secret_id}.mounts[{mount_index}].service")
            environment_name = _require_string(mount.get("env"), f"{app_id}.{secret_id}.mounts[{mount_index}].env")
            if service_name not in services:
                raise ManifestError(f"{app_id}.{secret_id}: unknown secret consumer {service_name!r}")
            if not re.fullmatch(r"[A-Z][A-Z0-9_]*", environment_name):
                raise ManifestError(f"{app_id}.{secret_id}: invalid environment name {environment_name!r}")
            mounts.append({"service": service_name, "env": environment_name})
        if not mounts:
            raise ManifestError(f"{app_id}.{secret_id}.mounts cannot be empty")
        secret["mounts"] = mounts
        secret_file = _secret_file_path(app_id, secret)
        if secret_file in secret_files:
            raise ManifestError(f"{app_id}: multiple secrets use {secret_file.name!r}")
        secret_files.add(secret_file)
        for mount in mounts:
            mount_key = (mount["service"], mount["env"])
            if mount_key in secret_mount_keys:
                raise ManifestError(
                    f"{app_id}: duplicate secret mount {mount['service']}.{mount['env']}"
                )
            secret_mount_keys.add(mount_key)
        normalized_secrets.append(secret)
    app["secrets"] = normalized_secrets

    internal_service = _internal_auth_secret(app)
    if internal_service is not None:
        auth = _require_dict(app.get("auth"), f"{app_id}.auth")
        _reject_unknown_fields(auth, AUTH_FIELDS, f"{app_id}.auth")
        _reject_unknown_fields(internal_service, INTERNAL_SERVICE_FIELDS, f"{app_id}.auth.internalService")
        service_name = _require_string(internal_service.get("name"), f"{app_id}.auth.internalService.name")
        consumer = _require_string(internal_service.get("service"), f"{app_id}.auth.internalService.service")
        if not SERVICE_NAME_RE.fullmatch(service_name) or consumer not in services:
            raise ManifestError(f"{app_id}: invalid internal Auth service declaration")
        if "mj_services" not in service_networks[consumer]:
            raise ManifestError(f"{app_id}.{consumer} must join mj_services to call Auth")
        secret_id = _require_string(
            internal_service.get("secretId"),
            f"{app_id}.auth.internalService.secretId",
        ).lower()
        if not SECRET_ID_RE.fullmatch(secret_id):
            raise ManifestError(f"{app_id}: invalid internal Auth secret id {secret_id!r}")
        if secret_id in secret_ids:
            raise ManifestError(f"{app_id}: internal Auth secret id conflicts with app secret {secret_id!r}")
        internal_service["name"] = service_name
        internal_service["service"] = consumer
        internal_service["secretId"] = secret_id
        internal_service["required"] = _require_bool(
            internal_service.get("required", True),
            f"{app_id}.auth.internalService.required",
        )
        if not internal_service["required"]:
            raise ManifestError(f"{app_id}.auth.internalService.required must be true")
        internal_service["generateBytes"] = _require_int(
            internal_service.get("generateBytes", 48),
            f"{app_id}.auth.internalService.generateBytes",
        )
        if internal_service["generateBytes"] < 32:
            raise ManifestError(f"{app_id}.auth.internalService.generateBytes must be at least 32")
        internal_secret_file = _secret_file_path(app_id, {"id": secret_id, "file": internal_service.get("file")})
        if internal_secret_file in secret_files:
            raise ManifestError(f"{app_id}: multiple secrets use {internal_secret_file.name!r}")
        additional = [
            _require_string(value, f"{app_id}.auth.internalService.additionalServices[]")
            for value in _require_list(internal_service.get("additionalServices", []),
                                       f"{app_id}.auth.internalService.additionalServices")
        ]
        if len(set([consumer, *additional])) != len(additional) + 1:
            raise ManifestError(f"{app_id}.auth.internalService.additionalServices contains duplicate consumers")
        for auth_consumer in [consumer, *additional]:
            if auth_consumer not in services:
                raise ManifestError(f"{app_id}: unknown internal Auth consumer {auth_consumer!r}")
            if "mj_services" not in service_networks[auth_consumer]:
                raise ManifestError(f"{app_id}.{auth_consumer} must join mj_services to call Auth")
            consumer_environment = _require_dict(
                services[auth_consumer].get("environment", {}), f"{app_id}.{auth_consumer}.environment",
            )
            configured_service_name = consumer_environment.get("SERVICE_NAME")
            if configured_service_name is not None and configured_service_name != service_name:
                raise ManifestError(f"{app_id}.{auth_consumer}.SERVICE_NAME conflicts with auth.internalService.name")
            if (auth_consumer, "AUTH_SERVICE_INTROSPECTION_SECRET") in secret_mount_keys:
                raise ManifestError(f"{app_id}.{auth_consumer}: AUTH_SERVICE_INTROSPECTION_SECRET is reserved for auth.internalService")
            if {"AUTH_SERVICE_INTROSPECTION_SECRET", "AUTH_SERVICE_INTROSPECTION_SECRET_FILE"}.intersection(consumer_environment):
                raise ManifestError(f"{app_id}.{auth_consumer} must not define AUTH_SERVICE_INTROSPECTION_SECRET or AUTH_SERVICE_INTROSPECTION_SECRET_FILE")
        if "additionalServices" in internal_service:
            internal_service["additionalServices"] = additional
        app["auth"] = {"internalService": internal_service}

    return app


def discover_manifests(root: Path) -> list[LoadedManifest]:
    manifests: list[LoadedManifest] = []
    app_ids: set[str] = set()
    for path in sorted((root / "apps").glob("*/app.manifest.yaml")):
        try:
            raw = loads_without_duplicate_keys(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, DuplicateJsonKeyError) as exc:
            raise ManifestError(
                f"{path}: manifests use the JSON subset of YAML and must contain valid JSON: {exc}"
            ) from exc
        app = _validate_manifest(_require_dict(raw, str(path)), path)
        if app["id"] in app_ids:
            raise ManifestError(f"Duplicate app id: {app['id']}")
        app_ids.add(app["id"])
        manifests.append(LoadedManifest(path=path, data=app))
    if not manifests:
        raise ManifestError("No apps/*/app.manifest.yaml files were found")
    _validate_cross_manifest(manifests)
    return manifests


def _validate_cross_manifest(manifests: list[LoadedManifest]) -> None:
    all_service_names = ROOT_SERVICES | {
        service_name
        for manifest in manifests
        for service_name in manifest.data["compose"]["services"]
    }
    service_owners: dict[str, str] = {}
    route_owners: dict[str, str] = {}
    internal_service_owners: dict[str, str] = {}
    resource_owners: dict[tuple[str, str], str] = {}
    explicit_resource_owners: dict[tuple[str, str], str] = {}
    container_owners: dict[str, str] = {}
    image_owners: dict[str, str] = {}
    secret_name_owners: dict[str, str] = {}
    subnet_owners: list[tuple[ipaddress.IPv4Network, str]] = []
    for manifest in manifests:
        app = manifest.data
        for service_name in app["compose"]["services"]:
            if service_name in ROOT_SERVICES:
                raise ManifestError(f"Compose service {service_name!r} is reserved by the platform")
            owner = service_owners.setdefault(service_name, app["id"])
            if owner != app["id"]:
                raise ManifestError(f"Compose service {service_name!r} is declared by both {owner} and {app['id']}")
        for route in app["routes"]:
            key = route["path"]
            owner = route_owners.setdefault(key, app["id"])
            if owner != app["id"]:
                raise ManifestError(
                    f"Gateway route {route['path']!r} is declared by both {owner} and {app['id']}"
                )
        internal_service = _internal_auth_secret(app)
        if internal_service is not None:
            service_name = internal_service["name"]
            owner = internal_service_owners.setdefault(service_name, app["id"])
            if owner != app["id"]:
                raise ManifestError(f"Auth internal service {service_name!r} is declared by both {owner} and {app['id']}")

        for section in ("networks", "volumes"):
            for resource_name, resource_value in app["compose"][section].items():
                resource_key = (section, resource_name)
                owner = resource_owners.setdefault(resource_key, app["id"])
                if owner != app["id"]:
                    raise ManifestError(
                        f"Compose {section[:-1]} {resource_name!r} is declared by both {owner} and {app['id']}"
                    )
                if isinstance(resource_value, dict) and resource_value.get("name"):
                    explicit_name = _require_string(
                        resource_value["name"],
                        f"{app['id']}.compose.{section}.{resource_name}.name",
                    )
                    explicit_key = (section, explicit_name)
                    descriptor = f"{app['id']}.{resource_name}"
                    if explicit_key in ROOT_EXPLICIT_RESOURCE_NAMES:
                        raise ManifestError(
                            f"Compose {section[:-1]} name {explicit_name!r} is reserved by the platform"
                        )
                    explicit_owner = explicit_resource_owners.setdefault(explicit_key, descriptor)
                    if explicit_owner != descriptor:
                        raise ManifestError(
                            f"Compose {section[:-1]} name {explicit_name!r} is used by both "
                            f"{explicit_owner} and {descriptor}"
                        )
                if section == "networks" and isinstance(resource_value, dict):
                    descriptor = f"{app['id']}.{resource_name}"
                    for subnet in _network_ipv4_subnets(resource_value):
                        for existing_subnet, existing_owner in subnet_owners:
                            if subnet.overlaps(existing_subnet):
                                raise ManifestError(
                                    f"Compose network subnet {subnet} used by {descriptor} overlaps "
                                    f"{existing_subnet} used by {existing_owner}"
                                )
                        subnet_owners.append((subnet, descriptor))

        for service_name, service in app["compose"]["services"].items():
            container_name = service.get("container_name")
            if container_name is not None:
                container_name = _require_string(container_name, f"{app['id']}.{service_name}.container_name")
                descriptor = f"{app['id']}.{service_name}"
                if container_name in ROOT_CONTAINER_NAMES:
                    raise ManifestError(f"Container name {container_name!r} is reserved by the platform")
                if container_name in all_service_names:
                    raise ManifestError(
                        f"Container name {container_name!r} conflicts with a Compose service name"
                    )
                owner = container_owners.setdefault(container_name, descriptor)
                if owner != descriptor:
                    raise ManifestError(
                        f"Container name {container_name!r} is used by both {owner} and {descriptor}"
                    )
            if isinstance(service.get("build"), dict) and service.get("image") is not None:
                image = _require_string(service["image"], f"{app['id']}.{service_name}.image")
                descriptor = f"{app['id']}.{service_name}"
                if image in ROOT_IMAGE_REFERENCES or "${NGINX_IMAGE" in image or "${REDIS_IMAGE" in image:
                    raise ManifestError(f"Image {image!r} is reserved by the platform")
                owner = image_owners.setdefault(image, app["id"])
                if owner != app["id"]:
                    raise ManifestError(f"Built image {image!r} is declared by both {owner} and {app['id']}")

        declared_secrets = [
            (secret["id"], _secret_name(app["id"], secret["id"]))
            for secret in app["secrets"]
        ]
        internal_service = _internal_auth_secret(app)
        if internal_service is not None:
            secret_id = internal_service["secretId"]
            declared_secrets.append((secret_id, _secret_name(app["id"], secret_id)))
        for secret_id, generated_name in declared_secrets:
            descriptor = f"{app['id']}.{secret_id}"
            owner = secret_name_owners.setdefault(generated_name, descriptor)
            if owner != descriptor:
                raise ManifestError(
                    f"Generated Compose secret name {generated_name!r} is used by both {owner} and {descriptor}"
                )

    prefix_routes = [
        (route["path"], manifest.app_id)
        for manifest in manifests
        for route in manifest.data["routes"]
        if not route["exact"] and route["path"] != "/"
    ]
    exact_routes = [
        (route["path"], manifest.app_id)
        for manifest in manifests
        for route in manifest.data["routes"]
        if route["exact"]
    ]
    for index, (path, owner) in enumerate(prefix_routes):
        for other_path, other_owner in prefix_routes[index + 1:]:
            if path.startswith(other_path) or other_path.startswith(path):
                raise ManifestError(
                    f"Gateway prefix routes {path!r} ({owner}) and {other_path!r} ({other_owner}) overlap"
                )
        for exact_path, exact_owner in exact_routes:
            is_platform_override = PLATFORM_EXACT_ROUTE_OWNERS.get(exact_path) == exact_owner
            if exact_owner != owner and exact_path.startswith(path) and not is_platform_override:
                raise ManifestError(
                    f"Gateway exact route {exact_path!r} ({exact_owner}) is inside prefix "
                    f"{path!r} owned by {owner}"
                )

    for manifest in manifests:
        app = manifest.data
        allowed_dependencies = set(app["compose"]["services"]) | ROOT_SERVICES
        for service_name, service in app["compose"]["services"].items():
            depends_on = service.get("depends_on", {})
            if isinstance(depends_on, dict):
                dependency_names = set(depends_on)
            elif isinstance(depends_on, list):
                dependency_names = set(depends_on)
            else:
                raise ManifestError(f"{app['id']}.{service_name}.depends_on must be a list or object")
            unknown_dependencies = sorted(dependency_names.difference(allowed_dependencies))
            if unknown_dependencies:
                raise ManifestError(
                    f"{app['id']}.{service_name} depends on service(s) outside the app: "
                    + ", ".join(unknown_dependencies)
                )


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        elif key in merged and isinstance(merged[key], list) and isinstance(value, list):
            merged[key] = [*merged[key], *[item for item in value if item not in merged[key]]]
        else:
            merged[key] = value
    return merged


def _backend_template() -> dict[str, Any]:
    return {
        "restart": "unless-stopped",
        "healthcheck": {
            "test": [
                "CMD-SHELL",
                "python - <<'PY'\nimport urllib.request\nurllib.request.urlopen('http://127.0.0.1:8000/api/health/', timeout=3).read()\nPY",
            ],
            "interval": "20s",
            "timeout": "5s",
            "retries": 10,
            "start_period": "40s",
        },
        "environment": {
            "PYTHONPATH": "/app",
            "DJANGO_DEBUG": "${DJANGO_DEBUG:-0}",
            "DJANGO_ALLOWED_HOSTS": "${DJANGO_ALLOWED_HOSTS:-localhost,127.0.0.1}",
            "DJANGO_CSRF_TRUSTED_ORIGINS": "${DJANGO_CSRF_TRUSTED_ORIGINS:-}",
            "CORS_ALLOWED_ORIGINS": "${CORS_ALLOWED_ORIGINS:-}",
            "CORS_ALLOW_ALL_ORIGINS": "${CORS_ALLOW_ALL_ORIGINS:-0}",
            "AUTH_INTROSPECTION_URL": "${AUTH_INTROSPECTION_URL:-http://auth-backend:8000/api/internal/auth/introspect}",
            "AUTH_ORG_INTERNAL_URL": "${AUTH_ORG_INTERNAL_URL:-http://auth-backend:8000/api/internal/org}",
            "AUTH_INTROSPECTION_TIMEOUT_SECONDS": "${AUTH_INTROSPECTION_TIMEOUT_SECONDS:-3}",
            "AUTH_TOKEN_TTL_SECONDS": "${AUTH_TOKEN_TTL_SECONDS:-1800}",
            "AUTH_SESSION_MAX_AGE_SECONDS": "${AUTH_SESSION_MAX_AGE_SECONDS:-43200}",
            "AUTH_TOKEN_CLOCK_LEEWAY_SECONDS": "${AUTH_TOKEN_CLOCK_LEEWAY_SECONDS:-30}",
            "AUTH_HISTORY_RETENTION_DAYS": "${AUTH_HISTORY_RETENTION_DAYS:-180}",
            "AUTH_COOKIE_NAME": "${AUTH_COOKIE_NAME:-mj_auth_token}",
            "AUTH_COOKIE_SAMESITE": "${AUTH_COOKIE_SAMESITE:-Lax}",
            "AUTH_COOKIE_SECURE": "${AUTH_COOKIE_SECURE:-}",
            "DB_ENGINE": "postgresql",
            "DB_PORT": "5432",
            "DJANGO_DISABLE_LOCAL_APP_MIGRATIONS": "0",
            "REDIS_URL": "redis://redis:6379/0",
            "MEDIA_ROOT": "/app/images",
            "STATIC_ROOT": "/app/staticfiles",
            "TZ": "Asia/Shanghai",
        },
    }


def _frontend_template() -> dict[str, Any]:
    return {
        "restart": "unless-stopped",
        "healthcheck": {
            "test": ["CMD-SHELL", "wget -q -O /dev/null http://127.0.0.1/ || exit 1"],
            "interval": "20s",
            "timeout": "5s",
            "retries": 10,
        },
    }


def _postgres_template() -> dict[str, Any]:
    return {
        "image": "${POSTGRES_IMAGE:-docker.m.daocloud.io/library/postgres:17-alpine}",
        "restart": "unless-stopped",
        "environment": {"TZ": "Asia/Shanghai"},
        "healthcheck": {
            "test": ["CMD-SHELL", "pg_isready -h 127.0.0.1 -U \"$${POSTGRES_USER}\" -d \"$${POSTGRES_DB}\""],
            "interval": "10s",
            "timeout": "5s",
            "retries": 12,
            "start_period": "30s",
        },
    }


def _apply_service_template(service: dict[str, Any]) -> dict[str, Any]:
    service = copy.deepcopy(service)
    template = service.pop("x-platform-template", None)
    if template == "backend":
        return _deep_merge(_backend_template(), service)
    if template == "frontend":
        return _deep_merge(_frontend_template(), service)
    if template == "postgres":
        return _deep_merge(_postgres_template(), service)
    return service


def _append_service_item(service: dict[str, Any], key: str, item: Any) -> None:
    values = service.setdefault(key, [])
    if not isinstance(values, list):
        raise ManifestError(f"Service {key} must be a list before platform injection")
    if item not in values:
        values.append(item)


def _inject_secret(
    compose: dict[str, Any],
    *,
    app_id: str,
    secret: dict[str, Any],
    mounts: Iterable[dict[str, str]],
) -> tuple[str, Path]:
    secret_name = _secret_name(app_id, secret["id"])
    secret_path = _secret_file_path(app_id, secret)
    secret_definition = {"file": f"./{secret_path.as_posix()}"}
    compose_secrets = compose.setdefault("secrets", {})
    if secret_name in compose_secrets:
        raise ManifestError(f"Duplicate generated Compose secret: {secret_name}")
    compose_secrets[secret_name] = secret_definition
    for mount in mounts:
        service = compose["services"].get(mount["service"])
        if service is None:
            raise ManifestError(f"Unknown secret consumer: {mount['service']}")
        environment = service.setdefault("environment", {})
        if not isinstance(environment, dict):
            raise ManifestError(f"{mount['service']}.environment must be an object")
        if mount["env"] in environment:
            raise ManifestError(f"{mount['service']} still defines plaintext {mount['env']}")
        file_environment = f"{mount['env']}_FILE"
        if file_environment in environment:
            raise ManifestError(f"{mount['service']} already defines {file_environment}")
        environment[file_environment] = f"/run/secrets/{secret_name}"
        _append_service_item(service, "secrets", {"source": secret_name, "target": secret_name})
    return secret_name, secret_path


def build_compose_overlay(
    manifests: list[LoadedManifest],
    *,
    registry_mount_source: str = "./.runtime",
) -> dict[str, Any]:
    compose: dict[str, Any] = {
        "services": {"gateway": {"networks": {}}},
        "networks": {},
        "volumes": {},
        "secrets": {},
    }
    for manifest in manifests:
        app = manifest.data
        app_compose = app["compose"]
        for service_name, raw_service in app_compose["services"].items():
            if service_name in compose["services"]:
                raise ManifestError(f"Duplicate generated service: {service_name}")
            compose["services"][service_name] = _apply_service_template(raw_service)
        for section in ("networks", "volumes"):
            for item_name, item_value in app_compose[section].items():
                if item_name in compose[section]:
                    raise ManifestError(f"Duplicate generated {section[:-1]}: {item_name}")
                compose[section][item_name] = item_value
        for network_name in app["gatewayNetworks"]:
            compose["services"]["gateway"]["networks"][network_name] = None

    for manifest in manifests:
        app = manifest.data
        for secret in app["secrets"]:
            _inject_secret(compose, app_id=app["id"], secret=secret, mounts=secret["mounts"])

    auth_backend = compose["services"].get("auth-backend")
    portal_backend = compose["services"].get("portal-backend")
    if auth_backend is None or portal_backend is None:
        raise ManifestError("The auth-backend and portal-backend services are required")

    registry_mount = (
        f"{registry_mount_source.rstrip('/')}/apps-registry.json:"
        "/run/platform/apps-registry.json:ro"
    )
    for service, sync_internal_services in ((auth_backend, True), (portal_backend, False)):
        _append_service_item(service, "volumes", registry_mount)
        environment = service.setdefault("environment", {})
        environment["APP_REGISTRY_FILE"] = "/run/platform/apps-registry.json"
        if sync_internal_services:
            environment["RUN_SYNC_INTERNAL_SERVICES"] = "1"

    for manifest in manifests:
        app = manifest.data
        internal_service = _internal_auth_secret(app)
        if internal_service is None:
            continue
        secret = {
            "id": internal_service["secretId"],
            "file": internal_service.get("file"),
        }
        secret_name, _secret_path = _inject_secret(
            compose,
            app_id=app["id"],
            secret=secret,
            mounts=[{"service": consumer, "env": "AUTH_SERVICE_INTROSPECTION_SECRET"}
                    for consumer in [internal_service["service"], *internal_service.get("additionalServices", [])]],
        )
        for consumer_name in [internal_service["service"], *internal_service.get("additionalServices", [])]:
            consumer = compose["services"][consumer_name]
            consumer.setdefault("environment", {})["SERVICE_NAME"] = internal_service["name"]
        _append_service_item(auth_backend, "secrets", {"source": secret_name, "target": secret_name})

    for section in ("networks", "volumes", "secrets"):
        if not compose[section]:
            compose.pop(section)
    return compose


def build_runtime_registry(manifests: list[LoadedManifest]) -> dict[str, Any]:
    apps: list[dict[str, Any]] = []
    auth_services: list[dict[str, Any]] = []
    for manifest in manifests:
        app = manifest.data
        portal = app["portal"]
        apps.append(
            {
                "id": app["id"],
                "name": app["name"],
                "description": app["description"],
                "icon": app["icon"],
                "status": app["status"],
                "order": app["order"],
                "portal": portal,
            }
        )
        internal_service = _internal_auth_secret(app)
        if internal_service is not None:
            secret_name = _secret_name(app["id"], internal_service["secretId"])
            auth_services.append(
                {
                    "appId": app["id"],
                    "serviceName": internal_service["name"],
                    "secretFile": f"/run/secrets/{secret_name}",
                }
            )
    apps.sort(key=lambda item: (item["order"], item["id"]))
    auth_services.sort(key=lambda item: item["serviceName"])
    canonical = json.dumps(
        {"schemaVersion": 1, "apps": apps, "authServices": auth_services},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return {
        "schemaVersion": 1,
        "revision": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "apps": apps,
        "authServices": auth_services,
    }


def _upstream_variable(service_name: str, port: int) -> str:
    return f"app_{service_name.replace('-', '_')}_{port}_url"


def _render_nginx(
    manifests: list[LoadedManifest], template: str, *, frontend_preview_origin: str | None = None,
) -> str:
    # Imported here to keep preview configuration optional for existing callers.
    from .frontend_preview import render_preview_gateway

    upstreams: dict[tuple[str, int], str] = {}
    route_blocks: list[str] = []
    preview_maps, preview_routes = (
        render_preview_gateway(frontend_preview_origin) if frontend_preview_origin else ("", "")
    )

    for manifest in manifests:
        app = manifest.data
        for route in app["routes"]:
            key = (route["target"], route["port"])
            upstreams[key] = _upstream_variable(*key)

    for manifest in manifests:
        app = manifest.data
        for route in app["routes"]:
            location_operator = "= " if route["exact"] else ""
            lines = [f"        location {location_operator}{route['path']} {{"]
            if (frontend_preview_origin and route["target"].endswith("-frontend")
                    and not (route["target"] == "auth-frontend" and route["path"] == "/auth")):
                lines.extend([
                    "            error_page 418 = @platform_frontend_preview;",
                    "            if ($platform_frontend_preview_enabled) { return 418; }",
                ])
            if route["clientMaxBodySize"]:
                lines.append(f"            client_max_body_size {route['clientMaxBodySize']};")
            if not route["proxyRequestBuffering"]:
                lines.append("            proxy_request_buffering off;")
            if route["rateLimit"]:
                rate_line = f"            limit_req zone={route['rateLimit']}"
                if route["burst"]:
                    rate_line += f" burst={route['burst']}"
                if route["nodelay"]:
                    rate_line += " nodelay"
                lines.append(f"{rate_line};")
            lines.append(f"            proxy_pass ${upstreams[(route['target'], route['port'])]};")
            lines.append("        }")
            route_blocks.append("\n".join(lines))

    if frontend_preview_origin:
        auth_frontend = next(
            (key for key in upstreams if key[0] == "auth-frontend"), None
        )
        if auth_frontend:
            auth_url = f"${upstreams[auth_frontend]}"
            # Login and its OAuth callback must remain reachable after a preview session expires.
            for location in ("= /auth/", "= /auth/result", "^~ /auth/assets/"):
                route_blocks.insert(0, "\n".join([
                    f"        location {location} {{",
                    f"            proxy_pass {auth_url};",
                    "        }",
                ]))

    upstream_lines = []
    for (service_name, port), variable in sorted(upstreams.items()):
        upstream_lines.append(f"        set ${variable} http://{service_name}:{port};")

    replacements = {
        "{{APP_UPSTREAMS}}": "\n".join(upstream_lines),
        "{{APP_ROUTES}}": "\n\n".join(filter(None, [preview_routes, *route_blocks])),
    }
    rendered = template
    for marker, value in replacements.items():
        if marker not in rendered:
            raise ManifestError(f"Gateway template is missing marker {marker}")
        rendered = rendered.replace(marker, value)
    rendered = rendered.replace("{{FRONTEND_PREVIEW_MAPS}}", preview_maps)
    if "{{APP_" in rendered:
        raise ManifestError("Gateway template contains unresolved app markers")
    return rendered


def _is_reparse_point(file_stat: os.stat_result) -> bool:
    attributes = int(getattr(file_stat, "st_file_attributes", 0))
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    return bool(attributes & reparse_flag)


def _ensure_private_output_directory(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    before = os.stat(path, follow_symlinks=False)
    if _is_reparse_point(before) or not stat.S_ISDIR(before.st_mode):
        raise ManifestError(f"Runtime output path must be a real directory: {path}")
    get_effective_uid = getattr(os, "geteuid", None)
    if get_effective_uid is not None and before.st_uid != get_effective_uid():
        raise ManifestError(f"Runtime output directory must be owned by the current user: {path}")
    current_mode = stat.S_IMODE(before.st_mode)
    if get_effective_uid is not None and current_mode != 0o700:
        if (
            not getattr(os, "O_DIRECTORY", 0)
            or not getattr(os, "O_NOFOLLOW", 0)
            or not hasattr(os, "fchmod")
        ):
            raise ManifestError(f"Unable to enforce private permissions on runtime output: {path}")
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            opened = os.fstat(descriptor)
            if (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino):
                raise ManifestError(f"Runtime output directory changed while being secured: {path}")
            os.fchmod(descriptor, 0o700)
            after = os.fstat(descriptor)
        finally:
            os.close(descriptor)
    else:
        after = os.stat(path, follow_symlinks=False)
    if (
        (before.st_dev, before.st_ino) != (after.st_dev, after.st_ino)
        or (get_effective_uid is not None and stat.S_IMODE(after.st_mode) != 0o700)
    ):
        raise ManifestError(f"Unable to secure runtime output directory: {path}")


def _atomic_write(path: Path, content: str, *, mode: int = 0o644) -> None:
    _ensure_private_output_directory(path.parent)
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    temporary = Path(temporary_name)
    committed = False
    try:
        set_descriptor_mode = getattr(os, "fchmod", None)
        if set_descriptor_mode is not None:
            set_descriptor_mode(descriptor, mode)
        payload = content.encode("utf-8")
        view = memoryview(payload)
        while view:
            written = os.write(descriptor, view)
            if written <= 0:
                raise OSError("Unable to finish writing runtime configuration")
            view = view[written:]
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = -1
        os.replace(temporary, path)
        committed = True
    finally:
        if descriptor >= 0:
            try:
                os.close(descriptor)
            except OSError:
                pass
        if not committed:
            try:
                temporary.unlink()
            except OSError:
                pass

    directory_descriptor = -1
    try:
        directory_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        directory_descriptor = os.open(path.parent, directory_flags)
        os.fsync(directory_descriptor)
    except OSError as exc:
        report_post_commit_warning(
            f"Runtime configuration was published, but its directory fsync was incomplete: {path}: {exc}"
        )
    finally:
        if directory_descriptor >= 0:
            try:
                os.close(directory_descriptor)
            except OSError:
                pass


def build_runtime_files(
    root: Path,
    manifests: list[LoadedManifest],
    *,
    registry_mount_source: str = "./.runtime",
) -> tuple[dict[str, Any], dict[str, Any], str]:
    registry = build_runtime_registry(manifests)
    compose = build_compose_overlay(manifests, registry_mount_source=registry_mount_source)
    template = (root / NGINX_TEMPLATE_PATH).read_text(encoding="utf-8")
    from .frontend_preview import load_pending_apps, load_preview_origin

    pending = load_pending_apps(root)
    unknown_pending = pending.difference(manifest.app_id for manifest in manifests)
    if unknown_pending:
        raise ManifestError(f"Unknown pending preview Apps: {', '.join(sorted(unknown_pending))}")
    gateway_manifests = []
    for manifest in manifests:
        if manifest.app_id not in pending:
            gateway_manifests.append(manifest)
            continue
        if manifest.data['portal']['visible']:
            raise ManifestError(f"{manifest.app_id}: hide the Portal entry while the frontend is pending review")
        data = copy.deepcopy(manifest.data)
        data['routes'] = [route for route in data['routes'] if not route['target'].endswith('-frontend')]
        gateway_manifests.append(LoadedManifest(manifest.path, data))
    nginx = _render_nginx(gateway_manifests, template, frontend_preview_origin=load_preview_origin(root))
    return registry, compose, nginx


def validate_runtime_model(root: Path, manifests: list[LoadedManifest]) -> None:
    build_runtime_files(root, manifests)


def prepare_runtime(
    root: Path,
    manifests: list[LoadedManifest],
    *,
    output_dir: Path | None = None,
) -> None:
    missing_secrets = [str(path) for _app, _secret, path in iter_manifest_secrets(manifests) if not (root / path).is_file()]
    if missing_secrets:
        raise ManifestError(
            "Missing app secret files; run `python3 scripts/appctl.py secrets ensure` first: "
            + ", ".join(missing_secrets)
        )
    runtime_dir = (output_dir or (root / RUNTIME_REGISTRY_PATH.parent)).resolve()
    try:
        relative_runtime_dir = runtime_dir.relative_to(root.resolve())
    except ValueError as exc:
        raise ManifestError("Runtime output directory must stay inside the repository") from exc
    registry_mount_source = f"./{relative_runtime_dir.as_posix()}"
    _ensure_private_output_directory(runtime_dir)
    registry, compose, nginx = build_runtime_files(
        root,
        manifests,
        registry_mount_source=registry_mount_source,
    )
    _atomic_write(runtime_dir / RUNTIME_REGISTRY_PATH.name, json.dumps(registry, ensure_ascii=False, indent=2) + "\n")
    _atomic_write(runtime_dir / RUNTIME_COMPOSE_PATH.name, json.dumps(compose, ensure_ascii=False, indent=2) + "\n")
    _atomic_write(runtime_dir / RUNTIME_NGINX_PATH.name, nginx)


def iter_manifest_secrets(
    manifests: list[LoadedManifest],
) -> Iterable[tuple[dict[str, Any], dict[str, Any], Path]]:
    for manifest in manifests:
        app = manifest.data
        for secret in app["secrets"]:
            yield app, secret, _secret_file_path(app["id"], secret)
        internal_service = _internal_auth_secret(app)
        if internal_service is not None:
            secret = {
                "id": internal_service["secretId"],
                "file": internal_service.get("file"),
                "required": True,
                "generateBytes": int(internal_service.get("generateBytes", 48)),
                "internalServiceName": internal_service["name"],
            }
            yield app, secret, _secret_file_path(app["id"], secret)


def _is_windows() -> bool:
    return os.name == "nt"


def _secret_path_stat(path: Path, *, directory: bool) -> os.stat_result:
    try:
        path_stat = os.stat(path, follow_symlinks=False)
    except FileNotFoundError as exc:
        kind = "directory" if directory else "file"
        raise ManifestError(f"Missing secret {kind}: {path}") from exc
    except OSError as exc:
        raise ManifestError(f"Unable to inspect secret path {path}: {exc}") from exc
    expected_type = stat.S_ISDIR if directory else stat.S_ISREG
    if stat.S_ISLNK(path_stat.st_mode) or _is_reparse_point(path_stat) or not expected_type(path_stat.st_mode):
        kind = "directory" if directory else "regular file"
        raise ManifestError(f"Secret path must be a real {kind}: {path}")
    return path_stat


def _secure_secret_path(path: Path, *, directory: bool) -> None:
    _secret_path_stat(path, directory=directory)
    if _is_windows():
        try:
            secure_private_path(path)
        except WindowsAclError as exc:
            raise ManifestError(f"Unable to secure Windows Secret ACL: {exc}") from exc
        return
    os.chmod(path, 0o700 if directory else 0o600)
    path_stat = _secret_path_stat(path, directory=directory)
    expected_mode = 0o700 if directory else 0o600
    if stat.S_IMODE(path_stat.st_mode) != expected_mode:
        raise ManifestError(f"Unable to enforce {expected_mode:04o} permissions on Secret path: {path}")


def _check_secret_path_security(path: Path, *, directory: bool) -> None:
    path_stat = _secret_path_stat(path, directory=directory)
    if _is_windows():
        try:
            check_private_acl(path)
        except WindowsAclError as exc:
            raise ManifestError(f"Unsafe Windows Secret ACL: {exc}") from exc
        return
    expected_mode = 0o700 if directory else 0o600
    if stat.S_IMODE(path_stat.st_mode) != expected_mode:
        kind = "directory" if directory else "file"
        raise ManifestError(f"Secret {kind} must have {expected_mode:04o} permissions: {path}")


def _secret_directory_chain(secrets_root: Path, parent: Path) -> list[Path]:
    try:
        relative_parent = parent.relative_to(secrets_root)
    except ValueError as exc:
        raise ManifestError(f"Secret path must stay inside {secrets_root}: {parent}") from exc
    directories = [secrets_root]
    current = secrets_root
    for component in relative_parent.parts:
        current = current / component
        directories.append(current)
    return directories


def _ensure_secret_directories(secrets_root: Path, parent: Path) -> None:
    for directory in _secret_directory_chain(secrets_root, parent):
        directory.mkdir(mode=0o700, exist_ok=True)
        _secure_secret_path(directory, directory=True)


def ensure_secrets(root: Path, manifests: list[LoadedManifest]) -> tuple[int, int]:
    created = 0
    existing = 0

    secrets_root = root / "secrets"
    secrets_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _secure_secret_path(secrets_root, directory=True)

    for app, secret, relative_path in iter_manifest_secrets(manifests):
        path = root / relative_path
        _ensure_secret_directories(secrets_root, path.parent)
        if os.path.lexists(path):
            _secure_secret_path(path, directory=False)
            existing += 1
            continue

        value = ""
        if int(secret.get("generateBytes", 0)) > 0:
            value = secrets_module.token_urlsafe(int(secret["generateBytes"]))
        if not value and secret.get("required", True):
            raise ManifestError(f"Cannot initialize required secret: {relative_path}")
        _atomic_write(path, f"{value}\n" if value else "", mode=0o600)
        _secure_secret_path(path, directory=False)
        created += 1

    return created, existing


def check_secret_permissions(root: Path, manifests: list[LoadedManifest]) -> None:
    secrets_root = root / "secrets"
    checked_directories: set[Path] = set()
    for _app, secret, relative_path in iter_manifest_secrets(manifests):
        path = root / relative_path
        for directory in _secret_directory_chain(secrets_root, path.parent):
            if directory not in checked_directories:
                _check_secret_path_security(directory, directory=True)
                checked_directories.add(directory)
        _check_secret_path_security(path, directory=False)
        value = path.read_text(encoding="utf-8").strip()
        if secret.get("required", True) and len(value) < 16:
            raise ManifestError(f"Required secret is too short: {relative_path}")
        if secret.get("internalServiceName") and len(value) < 32:
            raise ManifestError(f"Auth internal service secret must be at least 32 characters: {relative_path}")


def build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage manifest-driven platform applications")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    subparsers = parser.add_subparsers(dest="command", required=True)
    check_parser = subparsers.add_parser("check", help="validate app manifests and existing secret files")
    check_parser.add_argument("--skip-secrets", action="store_true", help="validate tracked configuration only")
    prepare_parser = subparsers.add_parser("prepare", help="generate Compose, gateway, Portal and Auth runtime files")
    prepare_parser.add_argument("--output-dir", help="write generated files to a staging directory")
    scaffold_parser = subparsers.add_parser("scaffold", help="create a validated standard App skeleton")
    scaffold_parser.add_argument("--app", required=True, help="lowercase App id")
    scaffold_parser.add_argument("--name", required=True, help="display name")
    scaffold_parser.add_argument("--description", default="", help="Portal description")
    scaffold_parser.add_argument("--icon", default="PanelsTopLeft", help="Lucide icon name")
    scaffold_parser.add_argument("--order", type=int, default=100, help="Portal sort order")
    apps_parser = subparsers.add_parser("apps", help="list manifest-managed applications")
    apps_parser.add_argument("--json", action="store_true", help="emit a JSON array for CI matrices")
    services_parser = subparsers.add_parser("services", help="list Compose services owned by one app")
    services_parser.add_argument("--app", required=True)
    secrets_parser = subparsers.add_parser("secrets", help="manage per-app secret files")
    secrets_subparsers = secrets_parser.add_subparsers(dest="secrets_command", required=True)
    secrets_ensure_parser = secrets_subparsers.add_parser(
        "ensure",
        help="create missing per-app secret files",
    )
    secrets_ensure_parser.add_argument(
        "--app",
        help="only initialize secrets owned by this App id",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_cli_parser().parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.command == "scaffold":
            from .scaffold import scaffold_app

            target = scaffold_app(
                root,
                app_id=args.app,
                name=args.name,
                description=args.description,
                icon=args.icon,
                order=args.order,
            )
            print(f"Created validated App skeleton: {target.relative_to(root)}")
            return 0
        manifests = discover_manifests(root)
        if args.command == "check":
            validate_runtime_model(root, manifests)
            if not args.skip_secrets:
                check_secret_permissions(root, manifests)
            suffix = "secret files skipped" if args.skip_secrets else "secret files validated"
            print(f"Validated {len(manifests)} app manifests and generated runtime model ({suffix})")
        elif args.command == "prepare":
            check_secret_permissions(root, manifests)
            output_dir = None
            if args.output_dir:
                output_dir = Path(args.output_dir)
                if not output_dir.is_absolute():
                    output_dir = root / output_dir
                output_dir = output_dir.resolve()
            prepare_runtime(root, manifests, output_dir=output_dir)
            print(f"Generated runtime configuration for {len(manifests)} apps")
        elif args.command == "services":
            app_id = str(args.app or "").strip().lower()
            manifest = next((item for item in manifests if item.app_id == app_id), None)
            if manifest is None:
                raise ManifestError(f"Unknown app id: {app_id}")
            for service_name in manifest.data["compose"]["services"]:
                print(service_name)
        elif args.command == "apps":
            app_ids = [manifest.app_id for manifest in manifests]
            if args.json:
                print(json.dumps(app_ids, separators=(",", ":")))
            else:
                for app_id in app_ids:
                    print(app_id)
        elif args.command == "secrets" and args.secrets_command == "ensure":
            selected_manifests = manifests
            selected_app_id = str(args.app or "").strip().lower()
            if selected_app_id:
                selected_manifests = [
                    manifest
                    for manifest in manifests
                    if manifest.app_id == selected_app_id
                ]
                if not selected_manifests:
                    raise ManifestError(f"Unknown app id: {selected_app_id}")
            created, existing = ensure_secrets(root, selected_manifests)
            scope = f" for {selected_app_id}" if selected_app_id else ""
            print(f"App secrets ready{scope}: {created} created, {existing} already present")
        else:
            raise ManifestError("Unsupported command")
    except (ManifestError, OSError) as exc:
        print(f"appctl: {exc}", file=os.sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
