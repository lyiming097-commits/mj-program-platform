from __future__ import annotations

import json
import os
import socket
import uuid
import urllib.error
import urllib.request
from typing import Any, Iterable


AUTH_ORG_PAGE_LIMIT = 100
AUTH_ORG_DEPARTMENT_BATCH_SIZE = 200
AUTH_ORG_USER_BATCH_SIZE = 500


class AuthOrgClientError(Exception):
    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


class AuthOrgRevisionChanged(AuthOrgClientError):
    pass


def _org_base_url() -> str:
    return os.getenv(
        "AUTH_ORG_INTERNAL_URL",
        "http://auth-backend:8000/api/internal/org",
    ).strip().rstrip("/")


def _internal_secret() -> str:
    return os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()


def _service_name() -> str:
    return os.getenv("SERVICE_NAME", "crm-backend").strip() or "crm-backend"


def _timeout_seconds() -> float:
    raw_value = os.getenv("AUTH_INTROSPECTION_TIMEOUT_SECONDS", "3").strip()
    try:
        return max(float(raw_value), 0.5)
    except ValueError:
        return 3.0


def _decode_error_payload(raw_body: bytes) -> str:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("error") or payload.get("message") or "").strip()


def _auth_org_post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    base_url = _org_base_url()
    secret = _internal_secret()
    if not base_url or not secret:
        raise AuthOrgClientError("Auth organization API is not configured", 503)

    url = f"{base_url}/{path.lstrip('/')}"
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Internal-Auth-Secret": secret,
            "X-Internal-Service": _service_name(),
            "X-Request-Id": uuid.uuid4().hex,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
            data = json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        message = _decode_error_payload(exc.read()) or "Auth organization API rejected the request"
        status_code = exc.code if exc.code in {400, 401, 403} else 503
        raise AuthOrgClientError(message, status_code) from exc
    except (urllib.error.URLError, socket.timeout, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AuthOrgClientError("Auth organization service unavailable", 503) from exc

    if not isinstance(data, dict) or not data.get("ok"):
        message = str(data.get("error") or data.get("message") or "Auth organization API returned an invalid response").strip() if isinstance(data, dict) else ""
        raise AuthOrgClientError(message or "Auth organization API returned an invalid response", 503)
    return data


def _iter_batches(values: Iterable, batch_size: int) -> Iterable[list]:
    batch = []
    for value in values:
        batch.append(value)
        if len(batch) >= batch_size:
            yield batch
            batch = []
    if batch:
        yield batch


def _unique_ordered(values: Iterable) -> list:
    result = []
    seen = set()
    for value in values:
        key = str(value or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(value)
    return result


def _int_sort_value(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _response_org_revision(response: dict[str, Any]) -> int:
    try:
        revision = int(response.get("orgRevision"))
    except (TypeError, ValueError) as exc:
        raise AuthOrgClientError("Auth organization API did not return orgRevision", 503) from exc
    if revision < 0:
        raise AuthOrgClientError("Auth organization API returned an invalid orgRevision", 503)
    return revision


def _require_org_revision(response: dict[str, Any], expected_revision: int | None) -> int:
    revision = _response_org_revision(response)
    if expected_revision is not None and revision != expected_revision:
        raise AuthOrgRevisionChanged("Auth organization changed while the snapshot was being read", 409)
    return revision


def fetch_departure_history(user_ids: Iterable[str], *, expected_revision: int | None = None) -> list[dict]:
    """Batch explicit CRM historical IDs; never enumerate the platform archive."""
    items = []
    revision = expected_revision
    for batch in _iter_batches(_unique_ordered(user_ids), AUTH_ORG_USER_BATCH_SIZE):
        response = _auth_org_post("users/departure-history", {"userIds": batch})
        revision = _require_org_revision(response, revision)
        rows = response.get("items")
        if not isinstance(rows, list) or {row.get("userId") for row in rows if isinstance(row, dict)} != set(batch):
            raise AuthOrgClientError("离职成员组织记录返回不完整，请重试", 503)
        items.extend(rows)
    return items


def _search_all(
    path: str,
    payload: dict[str, Any],
    *,
    expected_revision: int | None = None,
) -> tuple[list[dict], int]:
    items: list[dict] = []
    offset = 0
    snapshot_revision = expected_revision
    while True:
        response = _auth_org_post(
            path,
            {
                **payload,
                "limit": AUTH_ORG_PAGE_LIMIT,
                "offset": offset,
            },
        )
        snapshot_revision = _require_org_revision(response, snapshot_revision)
        page_items = response.get("items") if isinstance(response.get("items"), list) else []
        items.extend(item for item in page_items if isinstance(item, dict))
        count = int(response.get("count") or len(page_items) or 0)
        total = int(response.get("total") or 0)
        offset += AUTH_ORG_PAGE_LIMIT
        if not page_items or count <= 0:
            break
        if total and offset >= total:
            break
    return items, int(snapshot_revision or 0)


def _list_auth_departments_with_revision(*, expected_revision: int | None = None) -> tuple[list[dict], int]:
    return _search_all(
        "departments/search",
        {
            "keyword": "",
            "includeDepartmentPath": False,
        },
        expected_revision=expected_revision,
    )


def list_auth_departments() -> list[dict]:
    items, _revision = _list_auth_departments_with_revision()
    return items


def get_auth_organization_revision() -> int:
    return _response_org_revision(_auth_org_post("departments/search", {"limit": 1}))


def list_auth_employees(
    *,
    include_departments: bool = True,
    status: str = "all",
    account_status: str = "all",
) -> list[dict]:
    items, _revision = _list_auth_employees_with_revision(
        include_departments=include_departments,
        status=status,
        account_status=account_status,
    )
    return items


def _list_auth_employees_with_revision(
    *,
    include_departments: bool = True,
    status: str = "all",
    account_status: str = "all",
    expected_revision: int | None = None,
) -> tuple[list[dict], int]:
    return _search_all(
        "users/search",
        {
            "keyword": "",
            "status": status,
            "accountStatus": account_status,
            "includeDepartments": include_departments,
        },
        expected_revision=expected_revision,
    )


def get_auth_organization_snapshot(*, max_attempts: int = 3) -> tuple[list[dict], list[dict], int]:
    last_error: AuthOrgRevisionChanged | None = None
    for _attempt in range(max(int(max_attempts or 1), 1)):
        try:
            departments, revision = _list_auth_departments_with_revision()
            employees, revision = _list_auth_employees_with_revision(
                include_departments=True,
                status="all",
                account_status="all",
                expected_revision=revision,
            )
            return departments, employees, revision
        except AuthOrgRevisionChanged as exc:
            last_error = exc
    raise AuthOrgClientError(
        "Auth organization kept changing while CRM was reading the snapshot",
        503,
    ) from last_error


def list_auth_active_employees(*, include_departments: bool = True) -> list[dict]:
    return list_auth_employees(
        include_departments=include_departments,
        status="active",
        account_status="enabled",
    )


def build_auth_department_tree(departments: Iterable[dict] | None = None) -> list[dict]:
    flat_rows = list(departments) if departments is not None else list_auth_departments()
    node_by_id: dict[str, dict] = {}
    for row in flat_rows:
        dept_id = str(row.get("deptId") or row.get("dept_id") or row.get("id") or "").strip()
        if not dept_id:
            continue
        node = dict(row)
        node["children"] = []
        node_by_id[dept_id] = node

    roots: list[dict] = []
    for node in node_by_id.values():
        parent_id = str(node.get("parentDeptId") or node.get("parent_dept_id") or "").strip()
        parent = node_by_id.get(parent_id)
        if parent is None:
            roots.append(node)
        else:
            parent.setdefault("children", []).append(node)

    def sort_nodes(nodes: list[dict]) -> list[dict]:
        nodes.sort(key=lambda item: (
            _int_sort_value(item.get("deptId") or item.get("id")),
            str(item.get("name") or ""),
        ))
        for child in nodes:
            sort_nodes(child.get("children") or [])
        return nodes

    return sort_nodes(roots)


def get_auth_user_profiles(user_ids: Iterable[str], *, include_departments: bool = True) -> dict[str, dict]:
    normalized_user_ids = [
        str(user_id or "").strip()
        for user_id in _unique_ordered(user_ids)
        if str(user_id or "").strip()
    ]
    if not normalized_user_ids:
        return {}

    profiles: dict[str, dict] = {}
    snapshot_revision: int | None = None
    for batch in _iter_batches(normalized_user_ids, AUTH_ORG_USER_BATCH_SIZE):
        response = _auth_org_post(
            "users/departments",
            {
                "userIds": batch,
                "status": "active",
                "accountStatus": "enabled",
                "includeDepartmentPath": False,
                "includeEmployeeProfiles": include_departments,
            },
        )
        snapshot_revision = _require_org_revision(response, snapshot_revision)
        for item in response.get("items") if isinstance(response.get("items"), list) else []:
            if not isinstance(item, dict) or not item.get("matchesFilters"):
                continue
            user_id = str(item.get("userId") or "").strip()
            profile = item.get("employee") if isinstance(item.get("employee"), dict) else None
            if profile is None:
                profile = {
                    "userId": user_id,
                    "departments": item.get("departments") if isinstance(item.get("departments"), list) else [],
                }
            if user_id:
                profiles[user_id] = profile
    return profiles


def get_auth_department_employee_profiles(department_ids: Iterable[int | str]) -> dict[int, list[dict]]:
    normalized_department_ids: list[int] = []
    seen: set[int] = set()
    for raw_department_id in department_ids:
        try:
            department_id = int(raw_department_id)
        except (TypeError, ValueError):
            continue
        if department_id in seen:
            continue
        seen.add(department_id)
        normalized_department_ids.append(department_id)

    result: dict[int, list[dict]] = {}
    snapshot_revision: int | None = None
    for batch in _iter_batches(normalized_department_ids, AUTH_ORG_DEPARTMENT_BATCH_SIZE):
        response = _auth_org_post(
            "departments/employees",
            {
                "departmentIds": batch,
                "includeSubDepartments": True,
                "includeDepartments": True,
                "status": "active",
                "accountStatus": "enabled",
            },
        )
        snapshot_revision = _require_org_revision(response, snapshot_revision)
        for item in response.get("items") if isinstance(response.get("items"), list) else []:
            if not isinstance(item, dict):
                continue
            try:
                department_id = int(item.get("departmentId"))
            except (TypeError, ValueError):
                continue
            employees = item.get("items") if isinstance(item.get("items"), list) else []
            result[department_id] = [employee for employee in employees if isinstance(employee, dict)]
    return result
