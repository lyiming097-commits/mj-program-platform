"""Immutable Word uploads, scoped references and cached PDF previews."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import uuid
from zipfile import BadZipFile, ZipFile
from xml.etree import ElementTree

import olefile
from django.conf import settings
from django.http import FileResponse

from .api_utils import ApiError, api_view, audit, current_user, ok, require_permission
from .models import SolutionTemplateWorkingDraft, SolutionWorkingDraft
from .working_drafts import check_draft_revision


PRIVATE_DIRECTORY = "solution-word-attachments"
MAX_BYTES = 30 * 1024 * 1024
WORD_TYPES = {
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
FILE_ID = re.compile(r"^[0-9a-f]{32}$")
PREVIEW_VERSION = "writer-v1"
DOCUMENT_TYPES = {"application": "方案申报书", "construction": "建设方案"}
DEFAULT_DOCUMENT_TYPE = "application"


def _root():
    return Path(settings.MEDIA_ROOT) / PRIVATE_DIRECTORY


def attachments_from_configs(configs):
    return {
        str(name): config["word_attachments"]
        for name, config in (configs or {}).items()
        if isinstance(config, dict) and config.get("word_attachments")
    }


def audit_attachment_changes(request, kind, object_id, before, after):
    before = before if before is not None else {}
    after = after if after is not None else {}
    if before != after:
        audit(request, object_type=f"{kind}_word_attachment", object_id=object_id,
              action="update_references", before=before, after=after,
              summary="更新方案附件引用")


def _context(request, kind, object_id, *, write=False):
    if kind == "template":
        from .views_templates import _can_edit_template, _require_template_reader, _visible_template
        user = _require_template_reader(request)
        obj = _visible_template(user, object_id)
        editable = _can_edit_template(user, obj)
        draft = SolutionTemplateWorkingDraft.objects.filter(template=obj, user=user).first()
        from .template_attachments import template_word_references
        saved = template_word_references(obj.payload, obj.scope)
    else:
        from .views_sales import _crm_visible_solutions, _is_private_solution_workspace
        user = current_user(request)
        obj = _crm_visible_solutions(request, user).filter(pk=object_id).first()
        if not obj or _is_private_solution_workspace(obj, user):
            raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
        from .api_utils import permission_codes
        editable = bool({"*", "solution.edit"} & set(permission_codes(user)))
        if write:
            require_permission(request, "solution.edit")
            if obj.review_status == "pending":
                raise ApiError("该版本正在审核，不能上传附件", 409, "SOLUTION_PENDING")
        draft = SolutionWorkingDraft.objects.filter(solution=obj, user=user).first()
        saved = attachments_from_configs(obj.classroom_configs)
    if write and not editable:
        raise ApiError("无权限修改此方案的附件", 403, "FORBIDDEN")
    return user, obj, draft, saved, editable


def _contains(mapping, file_id):
    if isinstance(mapping, list):
        return any(isinstance(file, dict) and file.get("id") == file_id for file in mapping)
    return isinstance(mapping, dict) and any(
        isinstance(files, list) and any(isinstance(file, dict) and file.get("id") == file_id for file in files)
        for files in mapping.values()
    )


def _metadata(file_id):
    if not FILE_ID.fullmatch(str(file_id)):
        raise ApiError("附件不存在或无权访问", 404, "NOT_FOUND")
    try:
        data = json.loads((_root() / file_id / "metadata.json").read_text(encoding="utf-8"))
        if data["id"] != file_id or data["extension"] not in WORD_TYPES:
            raise ValueError()
        return data
    except (OSError, ValueError, KeyError):
        raise ApiError("附件不存在或无权访问", 404, "NOT_FOUND")


def _public_metadata(data):
    return {
        **{key: data[key] for key in ("id", "name", "size", "content_type")},
        "document_type": data.get("document_type", DEFAULT_DOCUMENT_TYPE),
    }


def _can_use(data, kind, obj, draft, saved, user, editable):
    if kind == "template":
        from .template_attachments import template_word_references
        draft_files = template_word_references(draft.payload if draft else {}, obj.scope)
    else:
        draft_files = (draft.payload or {}).get("roomWordAttachments") if draft else {}
    if _contains(saved, data["id"]) or _contains(draft_files, data["id"]):
        return True
    # A just-uploaded file can be opened before its first successful autosave.
    return bool(editable and data["uploaded_by"] == user.pk
                and data["origin"] == {"kind": kind, "id": obj.pk})


def normalize_attachment_map(value):
    """Normalize references without trusting client filenames or storage paths."""
    if not isinstance(value, dict):
        raise ApiError("方案附件格式无效", 422, "VALIDATION_ERROR")
    result = {}
    for room, files in value.items():
        if not isinstance(room, str) or not room.strip() or len(room) > 100 or not isinstance(files, list):
            raise ApiError("方案附件的教室归属无效", 422, "VALIDATION_ERROR")
        unique = {}
        for file in files:
            if not isinstance(file, dict):
                raise ApiError("方案附件格式无效", 422, "VALIDATION_ERROR")
            data = _metadata(file.get("id"))
            unique[data["id"]] = _public_metadata(data)
        if unique:
            result[room] = list(unique.values())
    return result


def validate_attachment_map(request, kind, obj, value):
    normalized = normalize_attachment_map(value)
    if not normalized:
        return normalized
    user, _, draft, saved, editable = _context(request, kind, obj.pk)
    origins = {}
    for files in normalized.values():
        for file in files:
            data = _metadata(file["id"])
            if _can_use(data, kind, obj, draft, saved, user, editable):
                continue
            origin = data["origin"]
            key = (origin["kind"], origin["id"])
            if key not in origins:
                origins[key] = _context(request, *key)
            source_user, source_obj, source_draft, source_saved, source_editable = origins[key]
            if not _can_use(data, key[0], source_obj, source_draft, source_saved, source_user, source_editable):
                raise ApiError("附件不存在或无权访问", 404, "NOT_FOUND")
    return normalized


def validate_config_attachments(request, solution, configs):
    mapping = validate_attachment_map(request, "solution", solution, attachments_from_configs(configs))
    for name, config in configs.items():
        if isinstance(config, dict) and "word_attachments" in config:
            config["word_attachments"] = mapping.get(name, [])
    return configs


def _validate_word(path, extension):
    try:
        if extension == ".docx":
            if olefile.isOleFile(str(path)):
                raise ApiError("请先取消 Word 文档的密码保护再上传", 422, "ENCRYPTED_WORD")
            with ZipFile(path) as archive:
                entries = archive.infolist()
                if len(entries) > 10000 or sum(entry.file_size for entry in entries) > 128 * 1024 * 1024:
                    raise ApiError("Word 文档解压后过大，无法处理", 422, "INVALID_WORD")
                if archive.getinfo("[Content_Types].xml").file_size > 1024 * 1024:
                    raise ValueError()
                types = ElementTree.fromstring(archive.read("[Content_Types].xml"))
                if not any(node.attrib.get("PartName") == "/word/document.xml" and node.attrib.get("ContentType") ==
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
                           for node in types):
                    raise ValueError()
                document = archive.getinfo("word/document.xml")
                if not document.file_size:
                    raise ValueError()
                # Parse the main document as well; a ZIP with renamed entries is not a Word document.
                with archive.open(document) as stream:
                    root = ElementTree.parse(stream).getroot()
                if root.tag not in {
                    "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}document",
                    "{http://purl.oclc.org/ooxml/wordprocessingml/main}document",
                }:
                    raise ValueError()
        else:
            with olefile.OleFileIO(str(path)) as archive:
                header = archive.openstream("WordDocument").read(32)
                if len(header) < 32 or header[:2] != b"\xec\xa5" or not (archive.exists("0Table") or archive.exists("1Table")):
                    raise ValueError()
                flags = int.from_bytes(header[10:12], "little")
                if flags & (0x0100 | 0x8000):
                    raise ApiError("请先取消 Word 文档的密码保护再上传", 422, "ENCRYPTED_WORD")
    except ApiError:
        raise
    except (OSError, ValueError, KeyError, BadZipFile, ElementTree.ParseError, RuntimeError):
        raise ApiError("文件内容不是有效的 Word 文档，请选择 .doc 或 .docx", 422, "INVALID_WORD")


def _store(uploaded, user, kind, obj, document_type=DEFAULT_DOCUMENT_TYPE):
    extension = Path(uploaded.name).suffix.lower()
    if extension not in WORD_TYPES:
        raise ApiError("仅支持上传 .doc、.docx Word 文档", 422, "UNSUPPORTED_FILE_TYPE")
    if not uploaded.size or uploaded.size > MAX_BYTES:
        raise ApiError("每份 Word 文档须大于 0 且不超过 30MB", 422, "FILE_TOO_LARGE")
    file_id = uuid.uuid4().hex
    folder = _root() / file_id
    folder.mkdir(parents=True, exist_ok=False)
    try:
        path = folder / ("original" + extension)
        digest = hashlib.sha256()
        with path.open("xb") as output:
            for chunk in uploaded.chunks():
                digest.update(chunk)
                output.write(chunk)
        _validate_word(path, extension)
        data = {
            "id": file_id, "name": Path(uploaded.name.replace("\\", "/")).name[:255],
            "size": uploaded.size, "content_type": WORD_TYPES[extension], "extension": extension,
            "sha256": digest.hexdigest(), "uploaded_by": user.pk, "origin": {"kind": kind, "id": obj.pk},
            "document_type": document_type,
        }
        (folder / "metadata.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return data
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise


def _convert_word(source, destination):
    executable = shutil.which(getattr(settings, "SOLUTION_WORD_OFFICE_BINARY", "libreoffice"))
    if not executable:
        raise ApiError("Word 预览服务暂不可用，请稍后重试或下载原文件", 503, "WORD_PREVIEW_UNAVAILABLE")
    with tempfile.TemporaryDirectory(prefix="mall-word-") as temporary:
        work = Path(temporary)
        profile = work / "profile"
        (profile / "user").mkdir(parents=True)
        (profile / "user" / "registrymodifications.xcu").write_text(
            '<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry">'
            '<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>'
            '<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>0</value></prop></item></oor:items>',
            encoding="utf-8",
        )
        local_source = work / ("document" + source.suffix)
        shutil.copyfile(source, local_source)
        process = subprocess.Popen([
            executable, "--headless", "--nologo", "--nodefault", "--norestore", "--nofirststartwizard",
            f"-env:UserInstallation={profile.as_uri()}", "--convert-to", "pdf:writer_pdf_Export", "--outdir", str(work), str(local_source),
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", "TMPDIR": str(work)}, cwd=work)
        try:
            process.communicate(timeout=getattr(settings, "SOLUTION_WORD_PREVIEW_TIMEOUT", 60))
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise ApiError("Word 预览转换超时，请重试或下载原文件", 504, "WORD_PREVIEW_TIMEOUT")
        pdf = work / "document.pdf"
        valid_pdf = False
        if not process.returncode and pdf.is_file():
            with pdf.open("rb") as result:
                valid_pdf = result.read(5) == b"%PDF-"
        if not valid_pdf:
            raise ApiError("Word 文档无法预览，请检查文件是否损坏或加密；也可下载原文件", 422, "WORD_PREVIEW_FAILED")
        shutil.copyfile(pdf, destination)


def _preview(data):
    cache = _root() / "previews"
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f"{PREVIEW_VERSION}-{data['sha256']}.pdf"
    if target.is_file():
        return target
    # Nonblocking file locks bound conversions across all Gunicorn workers.
    # The content lock also deduplicates concurrent requests for identical files.
    with (cache / f"{data['sha256']}.lock").open("a") as content_lock:
        try:
            fcntl.flock(content_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ApiError("该附件正在生成预览，请稍后重试", 503, "WORD_PREVIEW_BUSY")
        if target.is_file():
            return target
        for slot in range(2):
            with (cache / f"slot-{slot}.lock").open("a") as slot_lock:
                try:
                    fcntl.flock(slot_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                temporary = target.with_suffix(f".{uuid.uuid4().hex}.tmp")
                try:
                    _convert_word(_root() / data["id"] / ("original" + data["extension"]), temporary)
                    temporary.replace(target)
                    return target
                finally:
                    temporary.unlink(missing_ok=True)
        raise ApiError("预览服务繁忙，请稍后重试", 503, "WORD_PREVIEW_BUSY")


@api_view
def solution_word_attachments(request, object_id, kind="solution", file_id=None, preview=False):
    if request.method == "GET" and file_id is None:
        _context(request, kind, object_id)
        return ok({"document_types": list(DOCUMENT_TYPES), "default_document_type": DEFAULT_DOCUMENT_TYPE,
                   "company_template_shared_attachments": True})
    if request.method == "POST" and file_id is None:
        user, obj, draft, _, _ = _context(request, kind, object_id, write=True)
        check_draft_revision(draft, request.POST.get("_draft_revision"), obj if kind == "template" else None)
        uploaded = request.FILES.get("file")
        if uploaded is None:
            raise ApiError("请选择 Word 文档", 422, "FILE_REQUIRED")
        document_type = request.POST.get("document_type", DEFAULT_DOCUMENT_TYPE)
        if document_type not in DOCUMENT_TYPES:
            raise ApiError("方案文档类型无效", 422, "VALIDATION_ERROR")
        data = _store(uploaded, user, kind, obj, document_type)
        audit(request, object_type=f"{kind}_word_attachment", object_id=obj.pk,
              action="upload", after=_public_metadata(data), summary=f"上传{DOCUMENT_TYPES[document_type]} {data['name']}")
        return ok(_public_metadata(data), "Word 附件已上传", 201)
    if request.method != "GET" or file_id is None:
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")
    user, obj, draft, saved, editable = _context(request, kind, object_id)
    data = _metadata(file_id)
    if not _can_use(data, kind, obj, draft, saved, user, editable):
        raise ApiError("附件不存在或无权访问", 404, "NOT_FOUND")
    path = _preview(data) if preview else _root() / data["id"] / ("original" + data["extension"])
    if not path.is_file():
        raise ApiError("附件文件不存在", 404, "NOT_FOUND")
    audit(request, object_type=f"{kind}_word_attachment", object_id=obj.pk,
          action="preview" if preview else "download", after={"id": file_id, "name": data["name"]},
          summary=f"{'预览' if preview else '下载'}方案附件 {data['name']}")
    response = FileResponse(path.open("rb"), as_attachment=not preview,
                            filename=(Path(data["name"]).stem + ".pdf") if preview else data["name"],
                            content_type="application/pdf" if preview else data["content_type"])
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
