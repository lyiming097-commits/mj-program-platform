from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..shared.integrations.org_client import AuthOrgClientError
from ..shared.authentication import PlatformAuthentication
from .permissions import AuthenticatedPermission, PublicPermission
from .serializers import SessionSerializer
from .services import database_ready, metadata_snapshot, session_snapshot
from ..access.services import CanvasPreferenceService


class HealthAPIView(APIView):
    authentication_classes = []
    permission_classes = [PublicPermission]

    def get(self, request):
        return Response({"ok": True, "service": "dev-management-backend"})


class HealthLiveAPIView(HealthAPIView):
    pass


class HealthReadyAPIView(HealthAPIView):
    def get(self, request):
        try:
            database_ready()
        except Exception:
            return Response({"ok": False, "error": "数据库不可用", "code": "DATABASE_UNAVAILABLE"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"ok": True, "service": "dev-management-backend"})


class SessionAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AuthenticatedPermission]

    def get(self, request):
        try:
            return Response(SessionSerializer(session_snapshot(request)).data)
        except AuthOrgClientError:
            # Keep the authenticated identity even when the organization service is unavailable.
            principal = request.user
            snapshot = {
                "ok": True,
                "user_id": principal.user_id,
                "name": principal.name,
                "actor_user_id": principal.actor_user_id,
                "actor_name": principal.actor_name,
                "is_proxying": principal.is_proxy,
                "can_use_system_admin": principal.can_use_system_admin,
                "app_permission": "",
                "app_roles": [],
                "app_capabilities": [],
                "can_manage_app": False,
                "can_manage_permissions": False,
                "can_access_business": False,
            }
            from ..versions.main_access import main_access
            snapshot["version_main_access"] = main_access(request)
            canvas_preference = CanvasPreferenceService.snapshot(request)
            snapshot["canvas_appearance"] = canvas_preference["canvasAppearance"]
            snapshot["canvas_appearance_revision"] = canvas_preference["revision"]
            return Response(SessionSerializer(snapshot).data)


class MetadataAPIView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AuthenticatedPermission]

    def get(self, request):
        return Response(metadata_snapshot())
