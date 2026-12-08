from __future__ import annotations

import json
import os
import socket
import urllib.error
import urllib.request
import uuid


PAGE_LIMIT = 100


class AuthOrgClientError(Exception):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


def _post(path: str, payload: dict) -> dict:
    base_url = os.getenv("AUTH_ORG_INTERNAL_URL", "http://auth-backend:8000/api/internal/org").strip().rstrip("/")
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not base_url or not secret:
        raise AuthOrgClientError("Auth 组织架构接口未配置")
    request = urllib.request.Request(
        f"{base_url}/{path.lstrip('/')}",
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Auth-Secret": secret,
            "X-Internal-Service": os.getenv("SERVICE_NAME", "maijie-expense-backend").strip() or "maijie-expense-backend",
            "X-Request-Id": uuid.uuid4().hex,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            data = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8") or "{}")
        except (UnicodeDecodeError, json.JSONDecodeError):
            body = {}
        status_code = exc.code if exc.code in {400, 401, 403, 409} else 503
        raise AuthOrgClientError(str(body.get("error") or body.get("message") or "Auth 组织架构接口拒绝了请求"), status_code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthOrgClientError("Auth 组织架构服务暂不可用") from exc
    if not isinstance(data, dict) or data.get("ok") is not True:
        message = str(data.get("error") or data.get("message") or "Auth 组织架构接口返回格式错误") if isinstance(data, dict) else "Auth 组织架构接口返回格式错误"
        raise AuthOrgClientError(message)
    return data


def _all(path: str, payload: dict, expected_revision: int | None = None) -> tuple[list[dict], int]:
    items = []
    offset = 0
    revision = expected_revision
    while True:
        data = _post(path, {**payload, "limit": PAGE_LIMIT, "offset": offset})
        try:
            current_revision = int(data.get("orgRevision"))
        except (TypeError, ValueError) as exc:
            raise AuthOrgClientError("Auth 组织架构接口未返回有效版本") from exc
        if current_revision < 0 or (revision is not None and current_revision != revision):
            raise AuthOrgClientError("读取期间组织架构发生变化，请重试", 409)
        revision = current_revision
        page = [item for item in data.get("items", []) if isinstance(item, dict)]
        items.extend(page)
        offset += PAGE_LIMIT
        total = int(data.get("total") or 0)
        if not page or (total and offset >= total) or (not total and len(page) < PAGE_LIMIT):
            break
    return items, int(revision or 0)


def get_auth_organization_snapshot() -> tuple[list[dict], list[dict], int]:
    departments, revision = _all("departments/search", {"keyword": "", "includeDepartmentPath": True})
    employees, revision = _all(
        "users/search",
        {"keyword": "", "status": "active", "accountStatus": "enabled", "includeDepartments": True, "includeDepartmentPath": True},
        revision,
    )
    return departments, employees, revision


def build_department_tree(departments: list[dict]) -> list[dict]:
    nodes = {}
    for row in departments:
        department_id = str(row.get("deptId") or row.get("id") or "").strip()
        if department_id:
            nodes[department_id] = {**row, "deptId": department_id, "children": []}
    roots = []
    for department_id, node in nodes.items():
        parent = nodes.get(str(node.get("parentDeptId") or "").strip())
        (parent["children"] if parent and parent is not node else roots).append(node)

    def sort_rows(rows):
        rows.sort(key=lambda item: (int(item.get("order") or item.get("sortOrder") or 0), str(item.get("name") or ""), item["deptId"]))
        for row in rows:
            sort_rows(row["children"])

    sort_rows(roots)
    return roots
