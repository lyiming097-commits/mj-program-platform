from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
import uuid
from typing import Any


ORG_PAGE_LIMIT = 100


class AuthOrgClientError(Exception):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


class AuthOrgRevisionChanged(AuthOrgClientError):
    pass


def _timeout_seconds() -> float:
    try:
        return max(float(os.getenv("AUTH_INTROSPECTION_TIMEOUT_SECONDS", "3")), 0.5)
    except ValueError:
        return 3.0


def _post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    base_url = os.getenv(
        "AUTH_ORG_INTERNAL_URL",
        "http://auth-backend:8000/api/internal/org",
    ).strip().rstrip("/")
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    service_name = os.getenv("SERVICE_NAME", "product-archive-backend").strip() or "product-archive-backend"
    if not base_url or not secret:
        raise AuthOrgClientError("Auth organization API is not configured")

    request = urllib.request.Request(
        f"{base_url}/{path.lstrip('/')}",
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Auth-Secret": secret,
            "X-Internal-Service": service_name,
            "X-Request-Id": uuid.uuid4().hex,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            data = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        status_code = exc.code if exc.code in {400, 401, 403} else 503
        try:
            error_payload = json.loads(exc.read().decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            error_payload = {}
        message = str(error_payload.get("error") or "Auth organization API rejected the request").strip()
        raise AuthOrgClientError(message, status_code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthOrgClientError("Auth organization service unavailable") from exc
    if not isinstance(data, dict) or data.get("ok") is not True:
        message = str(data.get("error") or "Auth organization API returned an invalid response").strip() if isinstance(data, dict) else ""
        raise AuthOrgClientError(message or "Auth organization API returned an invalid response")
    return data


def _revision(data: dict[str, Any], expected: int | None = None) -> int:
    try:
        value = int(data.get("orgRevision"))
    except (TypeError, ValueError) as exc:
        raise AuthOrgClientError("Auth organization API did not return orgRevision") from exc
    if value < 0:
        raise AuthOrgClientError("Auth organization API returned an invalid orgRevision")
    if expected is not None and value != expected:
        raise AuthOrgRevisionChanged("Auth organization changed while reading the snapshot", 409)
    return value


def _search_all(path: str, payload: dict[str, Any], expected_revision: int | None = None) -> tuple[list[dict], int]:
    rows: list[dict] = []
    offset = 0
    snapshot_revision = expected_revision
    while True:
        data = _post(path, {**payload, "limit": ORG_PAGE_LIMIT, "offset": offset})
        snapshot_revision = _revision(data, snapshot_revision)
        page = data.get("items") if isinstance(data.get("items"), list) else []
        rows.extend(item for item in page if isinstance(item, dict))
        offset += ORG_PAGE_LIMIT
        total = int(data.get("total") or 0)
        if not page or (total and offset >= total):
            break
    return rows, int(snapshot_revision or 0)


def get_auth_organization_snapshot(max_attempts: int = 3) -> tuple[list[dict], list[dict], int]:
    last_error: Exception | None = None
    for _attempt in range(max(max_attempts, 1)):
        try:
            departments, revision = _search_all(
                "departments/search",
                {"keyword": "", "includeDepartmentPath": False},
            )
            employees, revision = _search_all(
                "users/search",
                {
                    "keyword": "",
                    "status": "active",
                    "accountStatus": "all",
                    "includeDepartments": True,
                },
                revision,
            )
            return departments, employees, revision
        except AuthOrgRevisionChanged as exc:
            last_error = exc
    raise AuthOrgClientError("Auth organization kept changing while reading the snapshot") from last_error


def get_auth_departments_snapshot() -> tuple[list[dict], int]:
    return _search_all(
        "departments/search",
        {"keyword": "", "includeDepartmentPath": False},
    )


def get_auth_user_department_ids(user_id: str) -> set[str]:
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        return set()
    data = _post(
        "users/departments",
        {
            "userIds": [normalized_user_id],
            "status": "all",
            "accountStatus": "all",
            "includeDepartmentPath": False,
            "includeEmployeeProfiles": False,
        },
    )
    _revision(data)
    items = data.get("items") if isinstance(data.get("items"), list) else []
    item = next((row for row in items if isinstance(row, dict) and str(row.get("userId") or "").strip() == normalized_user_id), None)
    if not item or item.get("found") is not True:
        return set()
    return {str(value).strip() for value in item.get("departmentIds") or [] if str(value).strip()}


def build_department_tree(departments: list[dict]) -> list[dict]:
    nodes: dict[str, dict] = {}
    for row in departments:
        dept_id = str(row.get("deptId") or row.get("id") or "").strip()
        if not dept_id:
            continue
        nodes[dept_id] = {**row, "children": []}
    roots: list[dict] = []
    for dept_id, node in nodes.items():
        parent_id = str(node.get("parentDeptId") or "").strip()
        parent = nodes.get(parent_id)
        if parent is None or parent_id == dept_id:
            roots.append(node)
        else:
            parent["children"].append(node)

    def sort_rows(rows: list[dict]) -> list[dict]:
        rows.sort(key=lambda item: (int(item.get("order") or item.get("sortOrder") or 0), str(item.get("name") or ""), str(item.get("deptId") or "")))
        for row in rows:
            sort_rows(row.get("children") or [])
        return rows

    return sort_rows(roots)
