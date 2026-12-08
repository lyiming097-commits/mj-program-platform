from rest_framework.views import APIView
from rest_framework.response import Response
from ..models import AppConfigurationRevision
from ..org_client import build_auth_department_tree
from ..shared.views import validated
from ..shared.serializers import record
from .queries import context, require_admin
from ..permissions import _employee_directory
from ..shared.errors import require
from .models import BusinessRoleRule
from .serializers import RuleSetSerializer
from .services import replace_rules


class CapabilitiesView(APIView):
    def get(self, request):
        ctx = context(request)
        from ..bootstrap import access_payload
        return Response(access_payload(ctx))


class RulesView(APIView):
    def payload(self):
        revision, _ = AppConfigurationRevision.objects.get_or_create(
            key="business-roles"
        )
        return {
            "ok": True,
            "revision": str(revision.revision),
            "permissionsVersion": 3,
            "items": [record(x) for x in BusinessRoleRule.objects.all()],
        }

    def get(self, request):
        require_admin(request)
        return Response(self.payload())

    def put(self, request):
        require_admin(request)
        replace_rules(context(request), validated(RuleSetSerializer, request))
        return Response(self.payload())


class DirectoryView(APIView):
    def get(self, request):
        require_admin(request)
        ctx = context(request)
        return Response(
            {
                "ok": True,
                "directorySource": "auth",
                "orgRevision": str(ctx.org_revision),
                "departments": build_auth_department_tree(ctx.departments),
                "employees": ctx.employees,
            }
        )


class PeopleView(APIView):
    """Minimal active Auth directory for business selectors, including effective roles."""

    def get(self, request):
        ctx = context(request)
        ctx.require_settlement()
        rules = list(BusinessRoleRule.objects.all())
        return Response({
            "ok": True, "orgRevision": str(ctx.org_revision),
            "employees": [{
                "userId": user_id, "name": row.get("rawName") or row.get("name") or user_id,
                "roles": sorted(ctx.employee_roles(user_id, rules)),
                "pinyin": row.get("pinyin", ""),
                "pinyinInitials": row.get("pinyinInitials", ""),
            } for user_id, row in _employee_directory(ctx.employees).items()],
            "departments": [{"value": str(row.get("deptId") or row.get("id")),
                             "label": row.get("name", "")}
                            for row in ctx.departments],
        })
