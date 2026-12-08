import time
from pathlib import Path

from .domains.context import public_storage
from .file_access import local_file_relative_path, product_archive_file_root
from .models import ProductArchiveCategory, ProductArchiveCertificate, ProductArchiveProduct


def _local_file_references(value):
    references = set()
    if isinstance(value, dict):
        for child in value.values():
            references.update(_local_file_references(child))
    elif isinstance(value, list):
        for child in value:
            references.update(_local_file_references(child))
    elif isinstance(value, str):
        relative_path = local_file_relative_path(value)
        if relative_path:
            references.add(relative_path)
    return references


@public_storage
def stored_file_references():
    # Uploads run inside one domain, while the file root is shared by all of
    # them. Materialize every domain's references before deciding what is orphaned.
    references = set()
    for payload in ProductArchiveProduct.objects.values_list("payload", flat=True).iterator():
        references.update(_local_file_references(payload))
    for payload, preview_url in ProductArchiveCertificate.objects.values_list("payload", "preview_url").iterator():
        references.update(_local_file_references(payload))
        references.update(_local_file_references(preview_url))
    for media in ProductArchiveCategory.objects.values_list("introduction_media", flat=True).iterator():
        if not isinstance(media, dict):
            continue
        files = media.get("files") if isinstance(media.get("files"), list) else []
        videos = media.get("videos") if isinstance(media.get("videos"), list) else []
        for item in [media.get("video"), *videos, *files]:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                references.add(item["path"])
    return references


def cleanup_orphaned_archive_files(*, older_than_seconds=86400, dry_run=False, limit=1000):
    root = product_archive_file_root()
    cutoff = time.time() - max(0, int(older_than_seconds))
    references = stored_file_references()
    removed = []
    for directory_name in ("product_images", "certificate_attachments", "product_videos", "product_materials", "category_media"):
        directory = root / directory_name
        if not directory.exists():
            continue
        for file_path in directory.rglob("*"):
            if len(removed) >= max(1, int(limit)):
                return removed
            if not file_path.is_file() or file_path.stat().st_mtime > cutoff:
                continue
            relative_path = file_path.relative_to(root).as_posix()
            if relative_path in references:
                continue
            removed.append(relative_path)
            if not dry_run:
                file_path.unlink(missing_ok=True)
    return removed
