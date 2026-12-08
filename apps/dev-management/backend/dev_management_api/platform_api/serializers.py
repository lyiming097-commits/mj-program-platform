from rest_framework import serializers


class SessionSerializer(serializers.Serializer):
    ok = serializers.BooleanField(default=True)
    userId = serializers.CharField(source="user_id")
    name = serializers.CharField()
    actorUserId = serializers.CharField(source="actor_user_id")
    actorName = serializers.CharField(source="actor_name")
    isProxying = serializers.BooleanField(source="is_proxying")
    canUseSystemAdmin = serializers.BooleanField(source="can_use_system_admin")
    appPermission = serializers.CharField(source="app_permission")
    appRoles = serializers.ListField(source="app_roles", child=serializers.CharField())
    appCapabilities = serializers.ListField(source="app_capabilities", child=serializers.CharField())
    canManageApp = serializers.BooleanField(source="can_manage_app")
    canManagePermissions = serializers.BooleanField(source="can_manage_permissions")
    canAccessBusiness = serializers.BooleanField(source="can_access_business")
    versionMainAccess = serializers.DictField(source="version_main_access")
    canvasAppearance = serializers.DictField(source="canvas_appearance")
    canvasAppearanceRevision = serializers.CharField(source="canvas_appearance_revision")
