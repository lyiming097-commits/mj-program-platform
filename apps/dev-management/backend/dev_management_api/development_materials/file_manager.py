"""File-manager operations. Workspace locks precede shared attachment/branch locks."""
from __future__ import annotations

import hashlib
import json
from pathlib import PurePosixPath
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ..attachments.models import Attachment, DevelopmentMaterialAttachment as File, DevelopmentMaterialOperation as Operation
from ..attachments.services import AttachmentService
from ..attachments.storage import StorageAdapter
from ..access.permission_service import scope_attachment_queryset
from ..versions.main_access import invalidate_attachment_access
from ..shared.audit import record_audit_change
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..shared.material_areas import material_area
from ..shared.services import actor_id, actor_name, public_no
from .services import (Folder, allowed, bump, clean_name, file_payload, folder_snapshot, folder_scope,
                       lock_workspace, parent_for, positive_id, product_scope, require_access, scope_filter, validate_product, check_workspace_revision, validate_workspace_context)


class NameConflict(DomainError):
    def __init__(self, key, name, path):
        super().__init__(f'“{name}”已存在，请选择处理方式', code='DEVELOPMENT_MATERIAL_NAME_CONFLICT', status_code=409)
        self.conflicts = [{'key': str(key), 'name': name, 'path': path}]


def ensure_visible(request, links):
    ids = {link.attachment_id for link in links}
    invalidate_attachment_access(request)
    visible = set(scope_attachment_queryset(raw_request(request), Attachment.objects.filter(pk__in=ids, deleted_at__isnull=True)).values_list('pk', flat=True))
    if ids - visible:
        raise DomainError('操作包含无权访问的文件，请核对资料权限', code='DEVELOPMENT_MATERIAL_RESTRICTED_FILES', status_code=403)


def files_in(workspace, folder):
    return File.objects.filter(workspace=workspace, folder=folder, attachment__deleted_at__isnull=True)


def available_name(workspace, folder, name):
    names = set(files_in(workspace, folder).values_list('name', flat=True))
    names.update(Folder.objects.filter(**scope_filter(tuple_scope(workspace), workspace), parent_folder=folder, deleted_at__isnull=True).values_list('name', flat=True))
    original, number = name, 1
    while name in names:
        suffix = PurePosixPath(original).suffix
        stem = original[:-len(suffix)] if suffix else original
        ending = f' ({number}){suffix}'
        name = stem[:255-len(ending)] + ending
        number += 1
    return name


def tuple_scope(workspace):
    source, identity = workspace.product_key.split(':', 1)
    return source, int(identity)


def prepare(request, data, *, write=True):
    require_access(request, write=write)
    scope = product_scope(data)
    validate_product(scope, write=write)
    workspace = lock_workspace(scope, collection_id=data.get('collectionId'), area=material_area(data))
    require_access(request, write=write, workspace=workspace)
    return scope, workspace


def check_revision(workspace, data):
    check_workspace_revision(workspace, data.get('expectedRevision'))


def operation_key(data):
    value = str(data.get('operationId', ''))
    try:
        UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise DomainError('请提供有效的操作编号', code='DEVELOPMENT_MATERIAL_OPERATION_REQUIRED')
    return value


def fingerprint(values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def receipt(workspace, request, data, values):
    key = operation_key(data)
    digest = fingerprint(values)
    previous = Operation.objects.filter(workspace=workspace, operation_id=key).first()
    if previous and (previous.actor_id != actor_id(request) or previous.fingerprint != digest):
        raise DomainError('操作编号已用于其他请求，请重新操作', code='DEVELOPMENT_MATERIAL_OPERATION_MISMATCH', status_code=409)
    return key, digest, previous.result if previous else None


def remember(workspace, request, key, digest, result):
    Operation.objects.create(workspace=workspace, operation_id=key, actor_id=actor_id(request), fingerprint=digest, result=result)
    return result


def remove_files(links):
    _, orphans = AttachmentService.remove_links(links)
    AttachmentService.clean_material_orphans(orphans)


def audit(request, workspace, action, before=None, after=None):
    record_audit_change(request, object_type='development_material_file', object_id=workspace.pk,
                        action=action, summary=f'{workspace.name or "开发资料"} {workspace.product_key}', before=before, after=after)


@transaction.atomic
def rename_file(request, identity, data):
    scope, workspace = prepare(request, data)
    check_revision(workspace, data)
    link = File.objects.filter(pk=identity, workspace=workspace, attachment__deleted_at__isnull=True).select_related('attachment').first()
    if not link:
        raise DomainError('文件不存在或不属于当前产品', code='DEVELOPMENT_MATERIAL_FILE_NOT_FOUND', status_code=404)
    ensure_visible(request, [link])
    name = clean_name(data.get('name'))
    if files_in(workspace, link.folder).filter(name=name).exclude(pk=link.pk).exists():
        raise DomainError('同级文件名称已存在', code='DEVELOPMENT_MATERIAL_FILE_NAME_EXISTS', status_code=409)
    before = file_payload(link)
    link.name, link.updated_by_user_id = name, actor_id(request)
    link.save(update_fields=['name', 'updated_at', 'updated_by_user_id'])
    revision = bump(workspace)
    audit(request, workspace, 'update', before, file_payload(link))
    return {'ok': True, 'revision': revision, 'file': file_payload(link)}


@transaction.atomic
def ensure_directories(request, data):
    scope, workspace = prepare(request, data)
    paths = data.get('paths')
    if not isinstance(paths, list) or any(not isinstance(p, str) for p in paths):
        raise DomainError('目录路径格式无效')
    parent = parent_for(scope, data.get('parentFolderId'), workspace)
    key, digest, previous = receipt(workspace, request, data, ['directories', data.get('parentFolderId'), paths])
    if previous is not None:
        return {**previous, 'revision': workspace.revision}
    check_revision(workspace, data)
    mapping, created = {}, []
    for path in sorted(set(paths), key=lambda p: (p.count('/'), p)):
        parts = path.split('/')
        cursor, prefix = parent, []
        for part in parts:
            name = clean_name(part)
            prefix.append(name)
            path_key = '/'.join(prefix)
            row = Folder.objects.filter(**scope_filter(scope, workspace), parent_folder=cursor, name=name, deleted_at__isnull=True).first()
            if row is None:
                row = Folder.objects.create(**scope_filter(scope, workspace), parent_folder=cursor, name=name,
                                            created_by_user_id=actor_id(request), updated_by_user_id=actor_id(request))
                created.append(folder_snapshot(row))
            mapping[path_key] = row.pk
            cursor = row
    revision = bump(workspace) if created else workspace.revision
    audit(request, workspace, 'create', after={'folders': created})
    return remember(workspace, request, key, digest, {'ok': True, 'revision': revision, 'folders': mapping})


def conflict_choice(data, key):
    choice = data.get('choices', {}).get(str(key)) if isinstance(data.get('choices', {}), dict) else None
    if choice not in (None, 'keep', 'skip', 'replace'):
        raise DomainError('重名处理方式无效')
    return choice


@transaction.atomic
def upload_file(request, data):
    scope, workspace = prepare(request, data)
    uploaded = data.get('file')
    if uploaded is None or not hasattr(uploaded, 'chunks'):
        raise DomainError('请选择要上传的文件', code='ATTACHMENT_FILE_REQUIRED')
    name = clean_name(uploaded.name)
    suffix = PurePosixPath(name).suffix.lower()
    if not (str(uploaded.content_type).startswith(('image/', 'video/')) or suffix in {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.txt', '.zip', '.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp', '.avif', '.ico', '.mp4', '.mov', '.webm', '.m4v', '.ogv'}):
        raise DomainError('不支持该文件类型', code='ATTACHMENT_TYPE_INVALID')
    if uploaded.size > settings.DEV_MANAGEMENT_ATTACHMENT_MAX_UPLOAD_BYTES:
        raise DomainError('附件不能超过500MB', code='ATTACHMENT_TOO_LARGE', status_code=413)
    folder_id = data.get('folderId')
    if folder_id not in (None, '', 'null') and not str(folder_id).isdigit():
        raise DomainError('目录编号无效')
    folder = parent_for(scope, int(folder_id) if str(folder_id or '').isdigit() else None, workspace)
    checksum = StorageAdapter.checksum(uploaded)
    choice = data.get('conflict') or None
    if choice not in (None, 'keep', 'skip', 'replace'):
        raise DomainError('重名处理方式无效')
    key, digest, previous = receipt(workspace, request, data, ['upload', folder.pk if folder else None, name, uploaded.size, checksum])
    if previous is not None:
        return {**previous, 'revision': workspace.revision}
    check_revision(workspace, data)
    existing = files_in(workspace, folder).filter(name=name).select_related('attachment').first()
    if existing:
        ensure_visible(request, [existing])
        if choice is None:
            raise NameConflict('upload', name, name)
        if choice == 'skip':
            return remember(workspace, request, key, digest, {'ok': True, 'skipped': True, 'revision': workspace.revision})
        if choice == 'keep':
            name = available_name(workspace, folder, name)
    storage_key = ''
    try:
        # Only switch associations after a full, validated save. Transaction rollback cleans new bytes.
        storage_key, url = StorageAdapter.save(uploaded)
        attachment = Attachment.objects.create(attachment_no=public_no('A'), original_name=uploaded.name,
            storage_key=storage_key, url=url, content_type=uploaded.content_type or 'application/octet-stream',
            size_bytes=uploaded.size, checksum=checksum, uploaded_by_user_id=actor_id(request), uploaded_by_name_snapshot=actor_name(request))
        before = file_payload(existing) if existing else None
        if existing and choice == 'replace':
            remove_files(File.objects.filter(pk=existing.pk))
        link = File.objects.create(workspace=workspace, folder=folder, attachment=attachment, name=name, updated_by_user_id=actor_id(request))
        revision = bump(workspace)
        invalidate_attachment_access(request)
        audit(request, workspace, 'update' if before and choice == 'replace' else 'create', before, file_payload(link))
        from ..attachments.upload_records import record_upload
        upload_record = record_upload(request, attachment, workspace=workspace, file_link=link, operation_key=f"workspace:{workspace.pk}:{key}")
        result = remember(workspace, request, key, digest, {'ok': True, 'revision': revision, 'fileId': link.pk, 'uploadRecordId': upload_record.pk})
    except BaseException:
        if storage_key:
            StorageAdapter.delete(storage_key)
        raise
    return result


def selected_items(workspace, scope, data):
    items = data.get('items')
    if not isinstance(items, list) or not items:
        raise DomainError('请先选择文件或文件夹')
    folders = {f.pk: f for f in Folder.objects.filter(**scope_filter(scope, workspace), deleted_at__isnull=True)}
    chosen_folders, chosen_files = set(), set()
    for item in items:
        if not isinstance(item, dict) or item.get('kind') not in ('file', 'folder'):
            raise DomainError('所选条目无效')
        identity = item.get('id')
        if isinstance(identity, bool) or not str(identity).isdigit():
            raise DomainError('所选条目编号无效')
        (chosen_folders if item['kind'] == 'folder' else chosen_files).add(int(identity))
    if chosen_folders - folders.keys():
        raise DomainError('文件夹不存在或不属于当前产品', status_code=404)
    files = {f.pk: f for f in File.objects.filter(workspace=workspace, attachment__deleted_at__isnull=True).select_related('attachment')}
    if chosen_files - files.keys():
        raise DomainError('文件不存在或不属于当前产品', status_code=404)
    def ancestry(identity):
        seen = set()
        while identity is not None and identity in folders and identity not in seen:
            seen.add(identity)
            identity = folders[identity].parent_folder_id
        return seen
    roots = [folders[i] for i in sorted(chosen_folders) if not (ancestry(folders[i].parent_folder_id) & chosen_folders)]
    covered = {i for i in folders if ancestry(i) & chosen_folders}
    top_files = [files[i] for i in sorted(chosen_files) if files[i].folder_id not in covered]
    all_files = [f for f in files.values() if f.folder_id in covered or f.pk in chosen_files]
    return roots, top_files, covered, all_files, folders


@transaction.atomic
def batch(request, data):
    scope, workspace = prepare(request, data)
    action = data.get('action')
    if action not in ('copy', 'move', 'delete'):
        raise DomainError('不支持的文件操作')
    key, digest, previous = receipt(workspace, request, data, [action, data.get('items'), data.get('targetFolderId'), data.get('choices', {})])
    if previous is not None:
        return {**previous, 'revision': workspace.revision}
    check_revision(workspace, data)
    roots, top_files, covered, all_files, folders = selected_items(workspace, scope, data)
    ensure_visible(request, all_files)
    before = {'folders': [folder_snapshot(folders[i]) for i in sorted(covered)], 'files': [file_payload(f) for f in all_files]}
    if action == 'delete':
        if data.get('confirmed') is not True:
            raise DomainError('请确认删除所选文件和文件夹', code='DEVELOPMENT_MATERIAL_DELETE_CONFIRM_REQUIRED', status_code=409)
        remove_files(File.objects.filter(pk__in=[f.pk for f in all_files]))
        Folder.objects.filter(pk__in=covered).update(deleted_at=timezone.now(), updated_at=timezone.now(), updated_by_user_id=actor_id(request))
    else:
        target = parent_for(scope, data.get('targetFolderId'), workspace)
        if target and target.pk in covered:
            raise DomainError('不能将文件夹复制或移动到自身或子目录', code='DEVELOPMENT_MATERIAL_FOLDER_CYCLE')
        # Lock attachment contents before creating/removing associations; shared references survive.
        AttachmentService.lock_for_link_changes([f.attachment_id for f in all_files])
        def transfer_file(link, destination, self_copy=False):
            if action == 'move' and link.folder_id == (destination.pk if destination else None):
                return
            name = available_name(workspace, destination, link.name) if self_copy else link.name
            existing = files_in(workspace, destination).filter(name=name).select_related('attachment').first()
            if existing:
                ensure_visible(request, [existing])
                choice = conflict_choice(data, link.pk)
                if choice is None:
                    raise NameConflict(link.pk, name, name)
                if choice == 'skip':
                    return
                if choice == 'keep':
                    name = available_name(workspace, destination, name)
                else:
                    remove_files(File.objects.filter(pk=existing.pk))
            if action == 'copy':
                File.objects.create(workspace=workspace, folder=destination, name=name, attachment=link.attachment, updated_by_user_id=actor_id(request))
            else:
                link.folder, link.name, link.updated_by_user_id = destination, name, actor_id(request)
                link.save(update_fields=['folder', 'name', 'updated_at', 'updated_by_user_id'])
        children, folder_files = {}, {}
        for row in folders.values():
            children.setdefault(row.parent_folder_id, []).append(row)
        for link in all_files:
            folder_files.setdefault(link.folder_id, []).append(link)
        def transfer_folder(source, destination, self_copy=False):
            # Iterative traversal avoids a recursion limit on user-maintained folder depth.
            pending, merged = [(source, destination, self_copy)], []
            while pending:
                current, parent, duplicate = pending.pop()
                if action == 'move' and current.parent_folder_id == (parent.pk if parent else None):
                    continue
                name = available_name(workspace, parent, current.name) if duplicate else current.name
                existing = Folder.objects.filter(**scope_filter(scope, workspace), parent_folder=parent, name=name, deleted_at__isnull=True).first()
                if action == 'move' and existing is None:
                    current.parent_folder = parent
                    current.updated_by_user_id = actor_id(request)
                    current.save(update_fields=['parent_folder', 'updated_at', 'updated_by_user_id'])
                    continue
                if existing is None:
                    existing = Folder.objects.create(**scope_filter(scope, workspace), parent_folder=parent, name=name,
                        created_by_user_id=actor_id(request), updated_by_user_id=actor_id(request))
                pending.extend((child, existing, False) for child in reversed(children.get(current.pk, [])))
                for link in folder_files.get(current.pk, []):
                    transfer_file(link, existing)
                if action == 'move':
                    merged.append(current)
            for current in reversed(merged):
                if not File.objects.filter(folder=current).exists() and not Folder.objects.filter(parent_folder=current, deleted_at__isnull=True).exists():
                    current.deleted_at = timezone.now()
                    current.save(update_fields=['deleted_at'])
        for root in roots:
            transfer_folder(root, target, action == 'copy' and root.parent_folder_id == (target.pk if target else None))
        for link in top_files:
            transfer_file(link, target, action == 'copy' and link.folder_id == (target.pk if target else None))
    revision = bump(workspace)
    invalidate_attachment_access(request)
    audit(request, workspace, 'delete' if action == 'delete' else 'update', before, {'operation': action, 'targetFolderId': data.get('targetFolderId')})
    return remember(workspace, request, key, digest, {'ok': True, 'revision': revision, 'folderCount': len(covered), 'fileCount': len(all_files)})


@transaction.atomic
def read_entries(request, data):
    from .services import list_materials
    result = list_materials(request, data)
    folder_id = data.get('folderId')
    folder_id = positive_id(folder_id, '目录编号') if folder_id not in (None, '') else None
    folder_map = {f['id']: f for f in result['folders']}
    if folder_id is not None and folder_id not in folder_map:
        raise DomainError('当前目录不存在或已删除', code='DEVELOPMENT_MATERIAL_FOLDER_NOT_FOUND', status_code=404)
    def path(identity):
        parts, seen = [], set()
        while identity in folder_map and identity not in seen:
            seen.add(identity)
            parts.insert(0, folder_map[identity]['name'])
            identity = folder_map[identity]['parentFolderId']
        return parts
    keyword = str(data.get('search', '')).strip().casefold()
    def inside(identity):
        if not keyword:
            return identity == folder_id
        seen = set()
        while identity is not None and identity not in seen:
            if identity == folder_id:
                return True
            seen.add(identity)
            identity = folder_map.get(identity, {}).get('parentFolderId')
        return folder_id is None
    entries = []
    for folder in result['folders']:
        if inside(folder['parentFolderId']) and (not keyword or keyword in folder['name'].casefold()):
            entries.append({k: v for k, v in folder.items() if k != 'files'} | {'kind': 'folder', 'path': path(folder['parentFolderId'])})
    files = result['rootFiles'] + [f for folder in result['folders'] for f in folder['files']]
    entries.extend({**f, 'id': f['fileId'], 'kind': 'file', 'path': path(f['parentFolderId'])}
                   for f in files if inside(f['parentFolderId']) and (not keyword or keyword in f['name'].casefold()))
    sort = data.get('sort', 'name-asc')
    key = sort.removesuffix('-desc').removesuffix('-asc')
    if key not in ('name', 'size', 'updatedAt'):
        key = 'name'
    entries.sort(key=lambda e: (str(e.get(key, '')).casefold() if key == 'name' else e.get(key) or (0 if key == 'size' else timezone.datetime.min.replace(tzinfo=timezone.get_current_timezone())), e['id']), reverse=sort.endswith('-desc'))
    entries.sort(key=lambda e: e['kind'] != 'folder')
    return {'ok': True, 'fileManagerVersion': 1, 'definitionId': result.get('definitionId'), 'revision': result['revision'], 'capabilities': result['capabilities'],
            'entries': entries, 'folders': [{k: v for k, v in f.items() if k != 'files'} for f in result['folders']],
            'restrictedFileCount': result['restrictedRootFileCount'] if folder_id is None else folder_map[folder_id]['restrictedFileCount']}


@transaction.atomic
def download_file(request, identity):
    from ..attachments.views import attachment_download_response
    require_access(request)
    link = File.objects.select_related('attachment', 'workspace').filter(pk=identity, attachment__deleted_at__isnull=True).first()
    if not link or link.workspace.deleted_at is not None or (link.folder_id and link.folder.deleted_at is not None):
        raise DomainError('文件不存在或已删除', status_code=404)
    validate_workspace_context(link.workspace, request.query_params, require_collection=True)
    require_access(request, workspace=link.workspace)
    validate_product(tuple_scope(link.workspace))
    ensure_visible(request, [link])
    link.attachment.original_name = link.name  # Response-only display name; never save the shared attachment.
    return attachment_download_response(link.attachment, request)


@transaction.atomic
def download_archive(request, data):
    from django.http import StreamingHttpResponse
    from django.utils.http import content_disposition_header
    from ..attachments.rate_limit import attachment_bandwidth_limiter, transfer_user_id
    from ..attachments.views import TRANSFER_CHUNK_BYTES
    import zipfile
    scope, workspace = prepare(request, data, write=False)
    roots, top_files, covered, all_files, folders = selected_items(workspace, scope, data)
    ensure_visible(request, all_files)
    entries = []
    children, folder_files = {}, {}
    for row in folders.values():
        children.setdefault(row.parent_folder_id, []).append(row)
    for link in all_files:
        folder_files.setdefault(link.folder_id, []).append(link)
    def walk(folder, prefix):
        pending = [(folder, prefix)]
        while pending:
            current, parent = pending.pop()
            name = parent + current.name + '/'
            entries.append((name, None))
            entries.extend((name + link.name, link.attachment) for link in folder_files.get(current.pk, []))
            pending.extend((child, name) for child in reversed(children.get(current.pk, [])))
    base_id = data.get('folderId')
    base_id = int(base_id) if str(base_id or '').isdigit() else None
    def relative_parent(identity):
        names, seen = [], set()
        while identity in folders and identity != base_id and identity not in seen:
            seen.add(identity)
            names.insert(0, folders[identity].name)
            identity = folders[identity].parent_folder_id
        return '/'.join(names) + ('/' if names else '')
    for folder in roots:
        walk(folder, relative_parent(folder.parent_folder_id))
    entries.extend((relative_parent(link.folder_id) + link.name, link.attachment) for link in top_files)
    # Legacy names could contain separators. Never create traversal/absolute ZIP paths.
    for name, attachment in entries:
        if name.startswith('/') or '\\' in name or any(part in ('.', '..') for part in name.rstrip('/').split('/')):
            raise DomainError('历史资料名称包含非法路径，请重命名后再下载')
        if attachment:
            try:
                with StorageAdapter.open(attachment.storage_key):
                    pass
            except OSError:
                raise DomainError('部分附件内容缺失，请刷新并联系管理员', status_code=404)
    class Sink:
        def __init__(self):
            self.chunks, self.offset = [], 0
        def write(self, value):
            self.chunks.append(value)
            self.offset += len(value)
            return len(value)
        def tell(self):
            return self.offset
        def flush(self):
            pass
        def drain(self):
            chunks, self.chunks = self.chunks, []
            return chunks
    user_id = transfer_user_id(request)
    def stream():
        sink = Sink()
        with zipfile.ZipFile(sink, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for name, attachment in entries:
                if attachment is None:
                    archive.writestr(name, b'')
                    yield from sink.drain()
                    continue
                info = zipfile.ZipInfo(name)
                info.file_size = attachment.size_bytes
                with archive.open(info, 'w', force_zip64=True) as target, StorageAdapter.open(attachment.storage_key) as source:
                    while True:
                        block = source.read(TRANSFER_CHUNK_BYTES)
                        if not block:
                            break
                        target.write(block)
                        for chunk in sink.drain():
                            attachment_bandwidth_limiter.throttle('download', user_id, len(chunk))
                            yield chunk
                yield from sink.drain()
        yield from sink.drain()
    response = StreamingHttpResponse(stream(), content_type='application/zip')
    response['Content-Disposition'] = content_disposition_header(True, f'{workspace.name or "开发资料"}.zip')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    response['X-Accel-Buffering'] = 'no'
    return response
