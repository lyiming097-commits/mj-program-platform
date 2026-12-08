from pathlib import Path
import sys
from urllib.parse import urlsplit


try:
    from platform_auth.middleware import AuthTokenMiddleware as PlatformAuthTokenMiddleware
    from platform_auth.security import SameOriginWriteMiddleware as PlatformSameOriginWriteMiddleware
except ModuleNotFoundError as exc:
    if exc.name != "platform_auth":
        raise
    for parent in Path(__file__).resolve().parents:
        shared_package = parent / "packages" / "platform-backend"
        if shared_package.is_dir():
            sys.path.insert(0, str(shared_package))
            break
    else:
        raise
    from platform_auth.middleware import AuthTokenMiddleware as PlatformAuthTokenMiddleware
    from platform_auth.security import SameOriginWriteMiddleware as PlatformSameOriginWriteMiddleware


class SameOriginWriteMiddleware(PlatformSameOriginWriteMiddleware):
    # HTTPS terminates at the platform gateway. Trust only the explicitly
    # configured public origins when the backend sees the internal HTTP hop.
    allow_trusted_origins = True


class AuthTokenMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "dev-management-backend"
    protected_prefixes = PlatformAuthTokenMiddleware.protected_prefixes + (
        "/internal/dev-management/v1/mall-requirements",
    )
    public_prefixes = PlatformAuthTokenMiddleware.public_prefixes + (
        "/api/dev-management/attachments/preview-assets/",
    )
    public_paths = PlatformAuthTokenMiddleware.public_paths | {
        "/api/dev-management/health/",
        "/api/dev-management/health/live",
        "/api/dev-management/health/ready",
        "/internal/dev-management/v1/mall-requirements/metadata",
        "/internal/dev-management/v1/mall-requirements/status-records",
    }

    def __call__(self, request):
        from django.conf import settings
        media_prefix = urlsplit(settings.MEDIA_URL).path
        if media_prefix and request.path.startswith(media_prefix):
            from django.http import HttpResponseNotFound
            from ..attachments.models import Attachment
            from ..versions.main_access import attachment_kinds, protected_attachment_allowed
            attachment = Attachment.objects.filter(storage_key=request.path[len(media_prefix):]).first()
            material_linked = attachment is not None and attachment.development_material_links.exists()
            if attachment is not None and (attachment_kinds(request).get(attachment.pk) or material_linked):
                def protected_media_response(authenticated_request):
                    from ..attachments.services import AttachmentService
                    from ..attachments.views import attachment_download_response
                    from ..access.permission_service import request_can_view_attachment
                    if not protected_attachment_allowed(authenticated_request, attachment) or (material_linked and not request_can_view_attachment(authenticated_request, attachment)) or not AttachmentService.queryset().filter(pk=attachment.pk).exists():
                        return HttpResponseNotFound()
                    response = attachment_download_response(attachment, authenticated_request)
                    response["Cache-Control"] = "private, no-store"
                    response["X-Content-Type-Options"] = "nosniff"
                    return response
                return ProtectedMediaAuthMiddleware(protected_media_response)(request)
        if request.path.startswith("/api/dev-management/attachments/preview-assets/"):
            from django.core import signing
            from ..attachments.views import PREVIEW_SCRIPT_SIGNING_SALT, PREVIEW_SCRIPT_MAX_AGE_SECONDS
            from ..versions.models import VersionBranch
            from ..versions.main_access import branch_kind
            try:
                token = request.path.rsplit("/", 1)[-1].removesuffix(".js")
                descriptor = signing.loads(token, salt=PREVIEW_SCRIPT_SIGNING_SALT, max_age=PREVIEW_SCRIPT_MAX_AGE_SECONDS)
                branches = VersionBranch.objects.filter(logs__attachment_links__attachment_id=descriptor["attachmentId"])
                if any(branch_kind(request, branch) for branch in branches):
                    return ProtectedPreviewAuthMiddleware(self.get_response)(request)
            except (KeyError, TypeError, ValueError, signing.BadSignature):
                pass  # The view returns 404 for invalid signatures.
        return super().__call__(request)


class ProtectedPreviewAuthMiddleware(PlatformAuthTokenMiddleware):
    default_service_name = "dev-management-backend"


class ProtectedMediaAuthMiddleware(ProtectedPreviewAuthMiddleware):
    def _is_protected(self, path):
        return True
