import json
import re
import uuid
from pathlib import Path

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt

from .file_access import resolve_product_archive_file_path
from .models import ProductArchiveCategory


VIDEO_LIMIT = 40 * 1024 * 1024
FILE_LIMIT = 20 * 1024 * 1024
FILE_COUNT_LIMIT = 12
VIDEO_COUNT_LIMIT = 12
TITLE_LIMIT = 200
BODY_LIMIT = 10000
FILE_TYPES = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}


def _error(message, status=400):
    return JsonResponse({"ok": False, "error": message}, status=status)


def _media(category):
    media = category.introduction_media or {}
    return media if isinstance(media, dict) else {}


def _valid_item(category, item):
    if not isinstance(item, dict):
        return False
    path = item.get("path")
    storage_id = item.get("storageCategoryId", category.pk)
    if type(storage_id) is not int or storage_id <= 0:
        return False
    return (isinstance(path, str) and isinstance(item.get("id"), str)
            and re.fullmatch(r"[a-f0-9]{32}", item["id"]) is not None
            and re.fullmatch(
                rf"category_media/{storage_id}/{item['id']}\.(?:mp4|webm|pdf|png|jpg|jpeg|webp)", path,
            ) is not None)


def category_video_items(category):
    media = _media(category)
    # Lazily preserve old single-video records; the first write moves them into
    # the playlist without copying files or changing their stable IDs.
    rows = media.get("videos") if isinstance(media.get("videos"), list) else [media.get("video")]
    return [item for item in rows if _valid_item(category, item)
            and Path(item["path"]).suffix.lower() in {".mp4", ".webm"}]


def category_media_payload(category):
    media = _media(category)
    videos = category_video_items(category)
    files = media.get("files") if isinstance(media.get("files"), list) else []

    def serialize(item, url):
        return {"id": item["id"], "name": str(item.get("name") or ""), "url": url,
                "size": item.get("size", 0)}

    def serialize_video(item, url):
        return {**serialize(item, url), "title": str(item.get("title") or item.get("name") or "系列介绍视频"),
                "body": str(item.get("body") or "")}

    return {
        "video": serialize_video(videos[0], f"/api/product-archive/categories/{category.pk}/media/video/")
        if videos else None,
        "videos": [serialize_video(item, f"/api/product-archive/categories/{category.pk}/media/videos/{item['id']}/")
                   for item in videos],
        "files": [
            serialize(item, f"/api/product-archive/categories/{category.pk}/media/files/{item['id']}/")
            for item in files if _valid_item(category, item)
        ],
        "revision": category.updated_at.isoformat(),
    }


def _category(category_id):
    return ProductArchiveCategory.objects.filter(pk=category_id).first()


def category_media_by_key(request, category_key):
    category = ProductArchiveCategory.objects.filter(key=category_key).only("pk").first()
    if category is None:
        return _error("分类不存在", 404)
    return category_media(request, category.pk)


@csrf_exempt
def category_media(request, category_id):
    if request.method == "GET":
        category = _category(category_id)
        if category is None:
            return _error("分类不存在", 404)
        return JsonResponse({"ok": True, **category_media_payload(category)})
    if request.method not in {"POST", "PATCH", "DELETE"}:
        return _error("请求方法不支持", 405)

    from .views import (
        PRODUCT_CATEGORY_CONFIGURATION_KEY,
        PRODUCT_PERMISSION_CONFIGURATION_KEY,
        invalidate_request_product_permission_context,
        lock_configuration_state,
        require_product_archive_permission_admin,
    )

    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied

    if request.method == "POST":
        kind = request.POST.get("kind")
        uploaded = request.FILES.get("file")
        if kind not in {"video", "file"} or uploaded is None or len(request.FILES) != 1:
            return _error("请选择要上传的视频或文件")
        limit = VIDEO_LIMIT if kind == "video" else FILE_LIMIT
        if int(getattr(uploaded, "size", 0) or 0) < 1 or uploaded.size > limit:
            return _error(f"文件大小必须在1字节至{limit // 1024 // 1024}MB之间", 413)
        try:
            content_length = int(request.META.get("CONTENT_LENGTH") or 0)
        except (TypeError, ValueError):
            content_length = 0
        if content_length > limit + 1024 * 1024:
            return _error("上传内容过大", 413)
        name = Path(str(uploaded.name or "").replace("\\", "/")).name[:160]
        suffix = Path(name).suffix.lower()
        head = uploaded.read(256)
        uploaded.seek(0)
        if kind == "video":
            from .views import uploaded_file_metadata

            detected_suffix, _ = uploaded_file_metadata(head)
            if suffix not in {".mp4", ".webm"} or suffix != detected_suffix:
                return _error("介绍视频仅支持MP4、WebM文件")
        elif suffix == ".webp":
            if not (head.startswith(b"RIFF") and head[8:12] == b"WEBP"):
                return _error("文件格式与内容不符")
        elif suffix not in FILE_TYPES or not head.startswith(FILE_TYPES[suffix]):
            return _error("介绍文件仅支持PDF、PNG、JPG、WebP")
        revision = request.POST.get("revision")
    else:
        try:
            body = json.loads(request.body)
        except (ValueError, TypeError):
            return _error("请求数据格式错误")
        if not isinstance(body, dict):
            return _error("请求数据格式错误")
        kind, revision = body.get("kind"), body.get("revision")
        if request.method == "DELETE" and kind not in {"video", "file"}:
            return _error("资料类型无效")

    stored_path = None
    try:
        with transaction.atomic():
            # Match category writes' lock order; permissions can be revoked
            # while this request waits, so discard the earlier request cache.
            lock_configuration_state(PRODUCT_CATEGORY_CONFIGURATION_KEY)
            lock_configuration_state(PRODUCT_PERMISSION_CONFIGURATION_KEY)
            invalidate_request_product_permission_context(request)
            denied = require_product_archive_permission_admin(request)
            if denied is not None:
                return denied
            category = ProductArchiveCategory.objects.select_for_update().filter(pk=category_id).first()
            if category is None:
                return _error("分类不存在", 404)
            if not revision or revision != category.updated_at.isoformat():
                return _error("分类资料已被其他用户修改，请刷新后重试", 409)
            media = _media(category)
            videos = category_video_items(category)
            files = list(media.get("files") if isinstance(media.get("files"), list) else [])
            if request.method == "PATCH":
                rows = body.get("videos")
                if not isinstance(rows, list) or len(rows) != len(videos):
                    return _error("请提交全部视频的标题、正文和顺序")
                existing = {item["id"]: item for item in videos}
                if any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows):
                    return _error("视频数据格式错误")
                if len({row["id"] for row in rows}) != len(rows) or set(existing) != {row["id"] for row in rows}:
                    return _error("视频列表已变化，请刷新后重试", 409)
                updated = []
                for row in rows:
                    title, text = row.get("title"), row.get("body", "")
                    if not isinstance(title, str) or not title.strip() or len(title) > TITLE_LIMIT:
                        return _error("视频标题不能为空且不能超过200字")
                    if not isinstance(text, str) or len(text) > BODY_LIMIT:
                        return _error("视频正文不能超过10000字")
                    updated.append({**existing[row["id"]], "title": title.strip(), "body": text.strip()})
                media = {**media, "video": None, "videos": updated}
            elif request.method == "POST":
                if kind == "file" and len(files) >= FILE_COUNT_LIMIT:
                    return _error("每个分类最多上传12个介绍文件")
                replacement_id = str(request.POST.get("id") or "") if kind == "video" else ""
                if replacement_id and not any(item["id"] == replacement_id for item in videos):
                    return _error("介绍视频不存在", 404)
                if kind == "video" and not replacement_id and len(videos) >= VIDEO_COUNT_LIMIT:
                    return _error("每个分类最多上传12个介绍视频")
                item_id = uuid.uuid4().hex
                stored_path = f"category_media/{category.pk}/{item_id}{suffix}"
                disk_path = resolve_product_archive_file_path(stored_path)
                disk_path.parent.mkdir(parents=True, exist_ok=True)
                with disk_path.open("wb") as output:
                    for chunk in uploaded.chunks():
                        output.write(chunk)
                item = {"id": item_id, "name": name, "path": stored_path, "size": uploaded.size}
                if kind == "video":
                    previous = next((row for row in videos if row["id"] == replacement_id), {})
                    item.update(title=previous.get("title") or Path(name).stem, body=previous.get("body") or "")
                    updated = [item if row["id"] == replacement_id else row for row in videos] if replacement_id else [*videos, item]
                    media = {**media, "video": None, "videos": updated}
                else:
                    media = {**media, "files": [*files, item]}
            elif kind == "video":
                video_id = str(body.get("id") or "")
                if video_id and not any(item["id"] == video_id for item in videos):
                    return _error("介绍视频不存在", 404)
                if not video_id and len(videos) > 1:
                    return _error("请选择要删除的视频")
                media = {**media, "video": None, "videos": [item for item in videos if item["id"] != video_id] if video_id else []}
            else:
                file_id = str(body.get("id") or "")
                if not any(item.get("id") == file_id for item in files if isinstance(item, dict)):
                    return _error("介绍文件不存在", 404)
                media = {**media, "files": [item for item in files if item.get("id") != file_id]}
            category.introduction_media = media
            category.save(update_fields=["introduction_media", "updated_at"])
            result = category_media_payload(category)
    except OSError:
        if stored_path:
            resolve_product_archive_file_path(stored_path).unlink(missing_ok=True)
        return _error("文件保存失败", 500)
    except Exception:
        if stored_path:
            resolve_product_archive_file_path(stored_path).unlink(missing_ok=True)
        raise
    return JsonResponse({"ok": True, **result})


def _serve_media(request, category_id, file_id=None, video_id=None):
    if request.method not in {"GET", "HEAD"}:
        return _error("请求方法不支持", 405)
    category = _category(category_id)
    if category is None:
        return _error("资料不存在", 404)
    media = _media(category)
    if file_id is None:
        videos = category_video_items(category)
        item = next((row for row in videos if row["id"] == video_id), None) if video_id else next(iter(videos), None)
    else:
        files = media.get("files") if isinstance(media.get("files"), list) else []
        item = next((row for row in files if isinstance(row, dict)
                     and row.get("id") == file_id), None)
    if not _valid_item(category, item):
        return _error("资料不存在", 404)
    disk_path = resolve_product_archive_file_path(item["path"])
    if not disk_path.is_file():
        return _error("资料不存在", 404)
    from .views import product_archive_file_response

    response = product_archive_file_response(disk_path, item.get("name") or disk_path.name, request)
    response["Cache-Control"] = "private, no-store"
    return response


@xframe_options_sameorigin
def category_video(request, category_id, video_id=None):
    return _serve_media(request, category_id, video_id=video_id)


@xframe_options_sameorigin
def category_file(request, category_id, file_id):
    return _serve_media(request, category_id, file_id)
