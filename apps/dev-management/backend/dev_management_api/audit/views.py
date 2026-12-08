from rest_framework import viewsets
from django.db.models import Count

from ..shared.authentication import PlatformAuthentication
from ..shared.pagination import DomainPagination
from .permissions import AuditPermission
from .serializers import AuditLogDetailSerializer, AuditLogSerializer
from .services import AuditService


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [AuditPermission]
    serializer_class = AuditLogSerializer
    pagination_class = DomainPagination

    def get_serializer_class(self):
        return AuditLogDetailSerializer if self.action == "retrieve" else AuditLogSerializer

    def get_queryset(self):
        from .main_access import scope_audits
        if self.request.query_params.get("includeFilterCounts", "").lower() == "true":
            from .models import AuditLog
            # Scope once, before omitting individual facets. Never aggregate a
            # broader queryset than the authorized list.
            if not hasattr(self, "_visible_audits"):
                self._visible_audits = scope_audits(self.request, AuditLog.objects.all())
            return AuditService.queryset(self.request.query_params, queryset=self._visible_audits)
        return scope_audits(self.request, AuditService.queryset(self.request.query_params))

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        if hasattr(self, "_visible_audits"):
            counts = {}
            for key, field in (("objectType", "object_type"), ("action", "action")):
                other = request.query_params.copy()
                other.pop(key, None)
                rows = AuditService.queryset(other, queryset=self._visible_audits).order_by().values(field).annotate(count=Count("pk", distinct=True))
                values = {str(row[field]): row["count"] for row in rows}
                counts[key] = {"total": sum(values.values()), "values": values}
            response.data["filterCounts"] = counts
        return response
