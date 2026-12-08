"""One-time, manifest-backed removal. No live structure/requirement business API."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tarfile

from django.core.files.storage import default_storage
from django.db import connections
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

APP = "prototype_management_api"
BEFORE = "0016_auditlog_idx_ps_audit_time_id"
AFTER = "0017_remove_structure_requirements"
MODELS = (
    "CustomProductTree", "CustomProductNode", "ProductComment", "ProductCommentAcceptance",
    "SoftwareDefect", "Attachment", "SoftwareDefectAttachment", "SchoolProjectStructureTree",
)
FILE_PREFIX = "prototype-management/software-requirements/"


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")).encode()


def digest(path):
    with Path(path).open("rb") as stream:
        return stream_digest(stream)


def stream_digest(stream):
    checksum = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        checksum.update(chunk)
    return checksum.hexdigest()


def identity(alias):
    connection = connections[alias]
    config = connection.settings_dict
    return {"vendor": connection.vendor, **{key: str(config.get(key, "")) for key in ("HOST", "PORT", "NAME")}}


def snapshot(apps, alias):
    result = {name: list(apps.get_model(APP, name).objects.using(alias).order_by("pk").values()) for name in MODELS}
    from django.db.models import Q
    result["legacy_associations"] = list(apps.get_model(APP, "PrototypeRequirement").objects.using(alias).filter(
        Q(association_tree__isnull=False) | Q(association_node__isnull=False) | Q(association_requirement__isnull=False)
    ).order_by("pk").values("id", "association_tree_id", "association_node_id", "association_requirement_id"))
    return result


def file_key(value):
    key = str(value)
    path = PurePosixPath(key)
    if (not key.startswith(FILE_PREFIX) or path.is_absolute() or ".." in path.parts
            or "\\" in key or "\x00" in key or str(path) != key):
        raise ValueError("发现非专属或不安全的文件路径，停止清理")
    # Local storage must not follow symlinks out of its configured media root.
    if hasattr(default_storage, "location"):
        root = Path(default_storage.location).resolve()
        candidate = root / key
        if not candidate.resolve().is_relative_to(root) or any(parent.is_symlink() for parent in (candidate, *candidate.parents) if parent != root):
            raise ValueError("附件路径包含符号链接，停止清理")
    return key


def write_json(path, value):
    temporary = path.with_name(path.name + ".partial")
    with temporary.open("wb") as stream:
        os.chmod(temporary, 0o600)
        stream.write(encoded(value))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def prepare(directory, database_backup, alias="default"):
    connection = connections[alias]
    executor = MigrationExecutor(connection)
    if (APP, AFTER) in executor.loader.applied_migrations:
        raise ValueError("模块已经移除；请使用原有清单执行附件清理")
    if (APP, BEFORE) not in executor.loader.applied_migrations:
        raise ValueError("请先将数据库迁移至 " + BEFORE)
    backup = Path(database_backup).resolve(strict=True)
    if not backup.is_file() or backup.stat().st_size == 0:
        raise ValueError("必须先提供有效的数据库备份")
    if connection.vendor == "postgresql":
        with backup.open("rb") as stream:
            if stream.read(5) != b"PGDMP":
                raise ValueError("PostgreSQL 备份必须使用 pg_dump -Fc")
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    manifest_path = directory / "manifest.json"
    if any((directory / name).exists() for name in ("manifest.json", "module-data.json", "attachments.tar")):
        raise ValueError("备份目录已有清单，请使用新的目录，避免覆盖")
    apps = executor.loader.project_state([(APP, BEFORE)]).apps
    data = snapshot(apps, alias)
    write_json(directory / "module-data.json", data)
    keys = {file_key(row["storage_key"]) for row in data["Attachment"] if row["storage_key"]}
    keys.update(file_key(row["cover_storage_key"]) for row in data["CustomProductNode"] if row["cover_storage_key"])
    files = []
    archive_path = directory / "attachments.tar"
    with tarfile.open(archive_path, "w") as archive:
        os.chmod(archive_path, 0o600)
        for key in sorted(keys):
            if not default_storage.exists(key):
                files.append({"key": key, "missing": True})
                continue
            with default_storage.open(key, "rb") as stream:
                checksum = stream_digest(stream)
            with default_storage.open(key, "rb") as stream:
                info = tarfile.TarInfo(key)
                info.size = default_storage.size(key)
                info.mode = 0o600
                archive.addfile(info, stream)
            files.append({"key": key, "sha256": checksum, "size": info.size})
    if encoded(data) != encoded(snapshot(apps, alias)):
        raise ValueError("备份期间数据发生变化，请暂停旧模块写入并重新准备")
    manifest = {"version": 1, "migration": AFTER, "database": identity(alias),
                "media_root": str(getattr(default_storage, "location", "")), "created_at": timezone.now().isoformat(),
                "snapshot_sha256": digest(directory / "module-data.json"),
                "counts": {key: len(rows) for key, rows in data.items()}, "files": files,
                "backups": [{"path": str(path), "sha256": digest(path)} for path in (backup, directory / "module-data.json", archive_path)]}
    write_json(manifest_path, manifest)
    return manifest_path


def read_manifest(path, alias):
    path = Path(path).resolve(strict=True)
    manifest = json.loads(path.read_text())
    if manifest.get("version") != 1 or manifest.get("migration") != AFTER or manifest.get("database") != identity(alias):
        raise ValueError("清理清单与当前数据库不匹配")
    if manifest.get("media_root") != str(getattr(default_storage, "location", "")):
        raise ValueError("清理清单与当前附件存储不匹配")
    backups = manifest.get("backups", [])
    if len(backups) != 3 or any(digest(item["path"]) != item["sha256"] for item in backups):
        raise ValueError("备份缺失或校验失败，停止移除")
    data = json.loads((path.parent / "module-data.json").read_text())
    if hashlib.sha256(encoded(data)).hexdigest() != manifest.get("snapshot_sha256"):
        raise ValueError("模块数据备份校验失败")
    expected_keys = {row["storage_key"] for row in data["Attachment"] if row["storage_key"]}
    expected_keys.update(row["cover_storage_key"] for row in data["CustomProductNode"] if row["cover_storage_key"])
    files = manifest.get("files", [])
    if {file_key(item["key"]) for item in files} != expected_keys or len(files) != len(expected_keys):
        raise ValueError("附件清单与数据备份不一致")
    # The archive itself is checked above; also verify each entry's payload.
    with tarfile.open(path.parent / "attachments.tar", "r") as archive:
        members = {member.name: member for member in archive.getmembers()}
        if set(members) != {item["key"] for item in files if not item.get("missing")}:
            raise ValueError("附件备份清单不一致")
        for item in files:
            if item.get("missing"):
                continue
            member = members[item["key"]]
            if not member.isfile() or member.size != item["size"]:
                raise ValueError("附件备份大小不一致")
            with archive.extractfile(member) as stream:
                if stream_digest(stream) != item["sha256"]:
                    raise ValueError("附件备份内容不一致")
    return manifest, data


def require_backup(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor == "postgresql":
        tables = [apps.get_model(APP, name)._meta.db_table for name in (*MODELS, "PrototypeRequirement")]
        with connection.cursor() as cursor:
            cursor.execute("LOCK TABLE " + ", ".join(connection.ops.quote_name(name) for name in tables) + " IN ACCESS EXCLUSIVE MODE")
    data = snapshot(apps, connection.alias)
    if not any(data.values()):
        return
    path = os.environ.get("PROTOTYPE_STRUCTURE_REMOVAL_MANIFEST", "")
    if not path:
        raise ValueError("结构树及需求仍有数据。请先运行 retire_structure_requirements --prepare 备份，并设置 PROTOTYPE_STRUCTURE_REMOVAL_MANIFEST")
    manifest, saved = read_manifest(path, connection.alias)
    if encoded(data) != encoded(saved):
        raise ValueError("结构树及需求在备份后发生变化，请重新备份并生成清单")
    # Files must still match the backup before their owning rows are dropped.
    for item in manifest["files"]:
        exists = default_storage.exists(item["key"])
        if exists == bool(item.get("missing")):
            raise ValueError("专属附件在备份后发生变化，请重新备份")
        if exists:
            with default_storage.open(item["key"], "rb") as stream:
                if stream_digest(stream) != item["sha256"]:
                    raise ValueError("专属附件内容在备份后发生变化，请重新备份")


def cleanup(path, alias="default"):
    import fcntl
    path = Path(path).resolve(strict=True)
    # A committed migration is required; never delete files before database removal.
    executor = MigrationExecutor(connections[alias])
    if (APP, AFTER) not in executor.loader.applied_migrations:
        raise ValueError("请先成功应用移除迁移，再清理文件")
    manifest, _ = read_manifest(path, alias)
    with (path.parent / "cleanup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        progress_path = path.parent / "cleanup-progress.json"
        progress = json.loads(progress_path.read_text()) if progress_path.exists() else {"deleted": [], "errors": {}}
        for item in manifest["files"]:
            key = file_key(item["key"])
            if key in progress["deleted"]:
                continue
            try:
                if default_storage.exists(key):
                    if item.get("missing"):
                        raise ValueError("原缺失路径出现新文件，拒绝删除")
                    with default_storage.open(key, "rb") as stream:
                        if stream_digest(stream) != item["sha256"]:
                            raise ValueError("文件已变化，拒绝删除")
                    default_storage.delete(key)
                progress["deleted"].append(key)
                progress["errors"].pop(key, None)
            except Exception as exc:
                progress["errors"][key] = type(exc).__name__ + ": " + str(exc)
            write_json(progress_path, progress)
        write_json(progress_path, progress)
    return progress
