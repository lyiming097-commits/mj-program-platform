import json
import os
import socket
import urllib.error
import urllib.request
import uuid


class AuthOrgError(Exception):
    pass


def _post(path, payload):
    base_url = os.getenv("AUTH_ORG_INTERNAL_URL", "http://auth-backend:8000/api/internal/org").strip().rstrip("/")
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not secret:
        raise AuthOrgError("Auth 组织服务凭据未配置")
    request = urllib.request.Request(
        f"{base_url}/{path.lstrip('/')}",
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Service": os.getenv("SERVICE_NAME", "maijie-mall-backend"),
            "X-Internal-Auth-Secret": secret,
            "X-Request-Id": uuid.uuid4().hex,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            result = json.loads(response.read().decode("utf-8") or "{}")
    except (urllib.error.URLError, socket.timeout, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthOrgError("Auth 组织服务暂不可用") from exc
    if not isinstance(result, dict) or not result.get("ok"):
        raise AuthOrgError(str(result.get("error") or result.get("message") or "Auth 组织服务返回异常"))
    return result


def _all(path, payload, expected_revision=None):
    items, offset = [], 0
    revision = expected_revision
    while True:
        result = _post(path, {**payload, "limit": 100, "offset": offset})
        current = int(result.get("orgRevision", -1))
        if current < 0 or (revision is not None and current != revision):
            raise AuthOrgError("组织架构在读取期间发生变化，请重试")
        revision = current
        page = [item for item in result.get("items", []) if isinstance(item, dict)]
        items.extend(page)
        offset += 100
        if not page or offset >= int(result.get("total") or len(items)):
            break
    return items, revision


def organization_snapshot():
    departments, revision = _all("departments/search", {"keyword": "", "includeDepartmentPath": True})
    employees, revision = _all(
        "users/search",
        {"keyword": "", "status": "active", "accountStatus": "enabled", "includeDepartments": True, "includeDepartmentPath": True},
        revision,
    )
    return departments, employees, revision


def organization_users():
    return _all(
        "users/search",
        {
            "keyword": "",
            "status": "active",
            "accountStatus": "enabled",
            "includeDepartments": True,
            "includeDepartmentPath": True,
        },
    )


def organization_user(user_id):
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        return None, None
    result = _post("users/search", {
        "keyword": normalized_user_id,
        "status": "active",
        "accountStatus": "enabled",
        "includeDepartments": True,
        "includeDepartmentPath": True,
        "limit": 20,
        "offset": 0,
    })
    revision = int(result.get("orgRevision", -1))
    if revision < 0:
        raise AuthOrgError("Auth 组织服务未返回有效版本")
    employee = next(
        (item for item in result.get("items", []) if str(item.get("userId") or "").strip() == normalized_user_id),
        None,
    )
    return employee, revision


def department_tree(departments):
    nodes = {}
    for row in departments:
        key = str(row.get("deptId") or row.get("id") or "").strip()
        if key:
            nodes[key] = {**row, "deptId": key, "children": []}
    roots = []
    for key, node in nodes.items():
        parent = nodes.get(str(node.get("parentDeptId") or "").strip())
        (parent["children"] if parent else roots).append(node)
    def sort(values):
        values.sort(key=lambda item: (str(item.get("name") or ""), item["deptId"]))
        for value in values:
            sort(value["children"])
    sort(roots)
    return roots
