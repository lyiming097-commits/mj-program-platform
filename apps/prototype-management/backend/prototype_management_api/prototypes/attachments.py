import hashlib
import warnings
from io import BytesIO
from pathlib import PurePosixPath
from xml.etree import ElementTree
from PIL import Image, UnidentifiedImageError
from django.conf import settings
from django.http import FileResponse
from .models import PrototypeAttachment
from .constants import MAX_DATABASE_ID
from ..shared.errors import ApiError


MAX_FILE_SIZE = 50 * 1024 * 1024
MAX_VERSION_SIZE = 100 * 1024 * 1024
MAX_FILES = 20
ALLOWED_EXTENSIONS = {
    ".pdf", ".html", ".htm", ".zip", ".txt", ".md", ".png", ".jpg", ".jpeg",
    ".gif", ".webp", ".svg", ".doc", ".docx", ".xls", ".xlsx", ".csv",
    ".ppt", ".pptx", ".json", ".css", ".js",
}
ARCHITECTURE_IMAGE_FORMATS = {
    ".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".gif": "GIF", ".webp": "WEBP",
}
ARCHITECTURE_EXTENSIONS = set(ARCHITECTURE_IMAGE_FORMATS) | {".svg"}
def _validate_architecture_image(content, extension):
    try:
        if extension == ".svg":
            text = content.decode("utf-8-sig")
            if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
                raise ValueError("SVG 不支持文档类型或实体声明")
            root = ElementTree.fromstring(text)
            if root.tag not in {"svg", "{http://www.w3.org/2000/svg}svg"}:
                raise ValueError("SVG 根节点必须为 svg")
        else:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(content)) as image:
                    if image.format != ARCHITECTURE_IMAGE_FORMATS[extension]:
                        raise ValueError("图片内容与扩展名不一致")
                    image.verify()
                with Image.open(BytesIO(content)) as image:
                    image.load()
    except (UnicodeError, ElementTree.ParseError, OSError, ValueError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("架构图必须是有效的 PNG、JPG/JPEG、GIF、WEBP 或 SVG 图片") from exc


def _read_attachment(category, uploaded):
    name = PurePosixPath(uploaded.name.replace("\\", "/")).name
    if not name or len(name) > 255 or any(ord(c) < 32 or ord(c) == 127 for c in name):
        raise ValueError("附件文件名无效")
    extension = PurePosixPath(name).suffix.lower()
    allowed = ARCHITECTURE_EXTENSIONS if category == "architecture" else ALLOWED_EXTENSIONS
    if extension not in allowed:
        raise ValueError(f"不支持此文件类型：{name}")
    file_limit = getattr(settings, "PROTOTYPE_FILE_SIZE_LIMIT", MAX_FILE_SIZE)
    if not 0 < uploaded.size <= file_limit:
        raise ValueError(f"附件不能为空，且单文件不能超过 50MB：{name}")
    content = uploaded.read(file_limit + 1)
    if not 0 < len(content) <= file_limit:
        raise ValueError(f"附件不能为空，且单文件不能超过 50MB：{name}")
    if category == "architecture":
        _validate_architecture_image(content, extension)
    return {"category": category, "name": name, "size": len(content), "content": content,
            "sha256": hashlib.sha256(content).hexdigest()}


def _validate_version_limits(count, total_size):
    if count > MAX_FILES:
        raise ValueError(f"每个版本最多上传 {MAX_FILES} 个文件")
    if total_size > MAX_VERSION_SIZE:
        raise ValueError("每个版本的附件合计不能超过 100MB")


def _uploaded_files(request):
    if set(request.FILES) - {"prototypeFiles", "otherFiles", "architectureFiles"}:
        raise ValueError("附件字段无效")
    prototypes, other = request.FILES.getlist("prototypeFiles"), request.FILES.getlist("otherFiles")
    architecture = request.FILES.getlist("architectureFiles")
    if not prototypes:
        raise ValueError("每个版本至少需要一个原型附件")
    uploaded = prototypes + other + architecture
    _validate_version_limits(len(uploaded), sum(f.size for f in uploaded))
    files = [_read_attachment(category, f) for category, group in
             [("prototype", prototypes), ("other", other), ("architecture", architecture)] for f in group]
    _validate_version_limits(len(files), sum(f["size"] for f in files))
    return files


def save_attachments(version, files):
    return PrototypeAttachment.objects.bulk_create([PrototypeAttachment(version=version, **file) for file in files])


def remove_attachments(version, attachment_ids):
    version.attachments.filter(pk__in=attachment_ids).delete()


def download_attachment(attachment_id):
    if not 0 < attachment_id <= MAX_DATABASE_ID:
        raise ApiError("原型或版本不存在", status=404, code="NOT_FOUND")
    attachment = PrototypeAttachment.objects.filter(
        pk=attachment_id, version__deleted_at__isnull=True, version__requirement__deleted_at__isnull=True,
    ).first()
    if attachment is None:
        raise ApiError("附件不存在或所属原型/版本已删除", status=404, code="ATTACHMENT_NOT_FOUND")
    response = FileResponse(BytesIO(bytes(attachment.content)), as_attachment=True, filename=attachment.name,
                            content_type="application/octet-stream")
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    response["Cache-Control"] = "private, no-store"
    return response
