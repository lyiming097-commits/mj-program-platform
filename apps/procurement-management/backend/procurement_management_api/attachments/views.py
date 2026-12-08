from pathlib import Path
from django.conf import settings
from django.http import FileResponse
from rest_framework.views import APIView
from ..shared.views import validated, item_response, page_response
from ..shared.serializers import record
from ..shared.errors import require
from ..access.queries import context
from .serializers import UploadInput
from .services import upload
from .queries import object_attachments, readable_attachment


class AttachmentView(APIView):
    def get(self, request, pk=None):
        ctx = context(request)
        if pk:
            row = readable_attachment(ctx, pk)
            file = Path(settings.MEDIA_ROOT) / row.storage_key
            require(file.is_file(), "附件内容未找到", code="FILE_NOT_FOUND", status=404)
            inline = (
                request.query_params.get("inline") == "1"
                and row.content_type in {"application/pdf", "image/jpeg", "image/png", "image/webp"}
            )
            response = FileResponse(
                file.open("rb"),
                as_attachment=not inline,
                filename=row.filename,
                content_type=row.content_type if inline else "application/octet-stream",
            )
            response["X-Content-Type-Options"] = "nosniff"
            response["Cache-Control"] = "private, no-store"
            return response
        kind, object_id = (
            request.query_params.get("objectType"),
            request.query_params.get("objectId"),
        )
        require(kind and object_id, "请指定附件所属对象")
        return page_response(request, object_attachments(ctx, kind, object_id))

    def post(self, request, pk=None):
        if pk is not None:
            return self.http_method_not_allowed(request)
        return item_response(
            record(upload(context(request), validated(UploadInput, request))),
            status=201,
        )
