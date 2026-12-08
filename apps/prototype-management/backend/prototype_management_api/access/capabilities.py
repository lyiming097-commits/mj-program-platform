"""Capability adapter: all data and authorization belong to this App."""
from prototype_management_api.access.permission_service import get_request_app_permission
from prototype_management_api.shared.authentication import raw_request


def request_has_permission(request, code):
    request = raw_request(request)
    if not getattr(request, "auth_user_id", ""):
        return False
    role = get_request_app_permission(request)
    return role == "admin" and code in {
        "content.delete", "configuration.manage", "business.access", "requirement.view",
        "directory.view", "requirement.create", "requirement.edit", "requirement.review", "attachment.upload",
    }
