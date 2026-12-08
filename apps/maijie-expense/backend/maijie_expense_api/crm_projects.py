"""Read the caller's visible CRM projects through its public API only."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.conf import settings


class CrmProjectError(ValueError):
    def __init__(self, message, status_code=503):
        super().__init__(message)
        self.status_code = status_code


def get_crm_project(request, project_id):
    headers = {"Accept": "application/json"}
    cookie_name = getattr(settings, "AUTH_COOKIE_NAME", "mj_auth_token")
    token = request.COOKIES.get(cookie_name)
    authorization = request.META.get("HTTP_AUTHORIZATION")
    if token:
        headers["Cookie"] = f"{cookie_name}={token}"
    if authorization:
        headers["Authorization"] = authorization
    if not token and not authorization:
        raise CrmProjectError("登录已失效，请重新登录后选择项目", 401)
    base = os.environ.get("CRM_API_BASE_URL", "http://crm-backend:8000/api/crm").rstrip("/")
    url = f"{base}/opportunities/{quote(project_id, safe='')}"
    try:
        with urlopen(Request(url, headers=headers), timeout=8) as response:
            payload = json.load(response)
    except HTTPError as exc:
        if exc.code == 401:
            raise CrmProjectError("登录已失效，请重新登录后选择项目", 401) from None
        if exc.code in (403, 404):
            raise CrmProjectError("所选 CRM 项目不存在或当前账号无权访问，请重新选择项目", 400) from None
        raise CrmProjectError("CRM 项目暂时无法核验，请稍后重试") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise CrmProjectError("CRM 项目暂时无法核验，请稍后重试") from None
    item = payload.get("item") if isinstance(payload, dict) else None
    if not isinstance(item, dict) or str(item.get("id") or "") != project_id:
        raise CrmProjectError("CRM 项目返回信息异常，请稍后重试")
    if item.get("deleted") or item.get("deletedAt"):
        raise CrmProjectError("所选 CRM 项目已删除，请重新选择项目", 400)
    name = str(item.get("name") or "").strip()
    if not name or len(name) > 255:
        raise CrmProjectError("CRM 项目名称无效，请先在 CRM 中核对")
    return {"id": project_id, "name": name}


def resolve_item_projects(request, items, previous, *, submit):
    """Verify new associations and submissions; retain saved draft snapshots."""
    from .project_settings import engineering_projects, item_project_bearers, project_bearers
    projects = None
    for item in items:
        project_id = item["crm_project_id"]
        if not project_id:
            item.get("recognition_data", {}).pop("projectBearers", None)
            continue
        old = previous.get(str(item["stable_id"]))
        if not submit and old and old.expense_attribution == "project" and old.crm_project_id == project_id:
            item["crm_project_name"] = old.crm_project_name
            item.setdefault("recognition_data", {})["projectBearers"] = item_project_bearers(old)
            continue
        if projects is None:
            projects = engineering_projects()
        if project_id not in projects:
            raise CrmProjectError("所选项目尚未转换为工程项目，请联系报销管理员在项目设置中转换后重新选择", 400)
        item["crm_project_name"] = projects[project_id]["name"]
        item.setdefault("recognition_data", {})["projectBearers"] = project_bearers(projects[project_id])
