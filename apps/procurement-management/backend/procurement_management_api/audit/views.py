from rest_framework.views import APIView
from ..shared.views import page_response
from ..access.queries import context
from ..shared.errors import require
from .queries import object_history


class AuditView(APIView):
    def get(self, request):
        kind, pk = (
            request.query_params.get("objectType"),
            request.query_params.get("objectId"),
        )
        require(kind and pk, "请指定审计所属对象")
        return page_response(request, object_history(context(request), kind, pk))
