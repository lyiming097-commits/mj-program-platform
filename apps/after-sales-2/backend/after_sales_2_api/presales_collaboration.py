"""Task discussion and personal drafts. Never expose drafts through task/history APIs."""
from django.db import transaction
from django.http import JsonResponse
from . import presales_tasks as tasks
from .models import PresalesTaskComment, PresalesTaskDraft
from .presales_accounting import check_keys, request_key
from .services import create_audit_fields, touch_audit


def text_value(raw, allow_empty=False):
    if not isinstance(raw, str) or len(raw) > 10000 or (not allow_empty and not raw.strip()):
        tasks.fail('内容须为一至一万字')
    return raw


def comment_json(row):
    return {'id': row.pk, 'text': row.text, 'kind': row.kind, 'authorUserId': row.created_by,
            'authorName': row.author_name, 'createdAt': row.created_at.isoformat()}


def draft_json(row):
    return {'text': row.text if row else '', 'revision': row.revision if row else 0,
            'updatedAt': row.updated_at.isoformat() if row else None}


def can_write(row):
    return bool(not row.project.deleted_at and row.project.status not in {'completed', 'cancelled'}
                and row.status not in {'pending_review', 'completed', 'cancelled'})


def own_draft(request, row):
    return PresalesTaskDraft.objects.filter(task=row, user_id=request.auth_user_id).first()


def check_draft_revision(row, raw):
    if type(raw) is not int or raw != (row.revision if row else 0):
        tasks.fail('个人草稿已在其他窗口更新，请重新读取后核对', 'DRAFT_REVISION_CONFLICT', 409)


@tasks.endpoint(['GET', 'POST'])
def comments(request, task_id):
    if request.method == 'GET':
        request._presales_detail_access = True
        row = tasks.get_task(request, task_id)
        try:
            page = int(request.GET.get('page', 1))
            if page < 1 or page > 1000000:
                raise ValueError
        except ValueError:
            tasks.fail('页码无效')
        qs = row.comments.all()
        return JsonResponse({'ok': True, 'items': [comment_json(c) for c in qs[(page-1)*30:page*30]],
                             'page': page, 'total': qs.count(), 'pageSize': 30,
                             'abilities': {'canWrite': can_write(row)}})
    payload = tasks.body(request)
    check_keys(payload, ['text', 'requestKey', 'expectedRevision', 'draftRevision'], ['text', 'requestKey', 'expectedRevision'])
    text, token = text_value(payload['text']).strip(), request_key(payload['requestKey'])
    with transaction.atomic():
        row = tasks.locked_task(request, task_id)
        old = row.comments.filter(created_by=request.auth_user_id, request_key=token).first()
        if old:
            if old.text != text or old.kind != 'reply':
                tasks.fail('请求编号已用于其他内容', 'IDEMPOTENCY_CONFLICT', 409)
            return JsonResponse({'ok': True, 'item': comment_json(old)})
        tasks.version(row, payload)
        tasks.editable(row)
        personal = own_draft(request, row)
        if 'draftRevision' in payload:
            check_draft_revision(personal, payload['draftRevision'])
        item = PresalesTaskComment.objects.create(task=row, text=text, request_key=token,
                    author_name=getattr(request, 'auth_user_name', '') or request.auth_user_id, **create_audit_fields(request))
        if 'draftRevision' in payload and personal:
            personal.text = ''
            personal.revision += 1
            touch_audit(personal, request)
            personal.save()
        # Comments do not change task revision or review snapshots.
        tasks.audit(request, row, '回复', commentId=item.pk)
        return JsonResponse({'ok': True, 'item': comment_json(item)}, status=201)


@tasks.endpoint(['GET', 'PATCH', 'DELETE'])
def draft(request, task_id):
    if request.method == 'GET':
        request._presales_detail_access = True
        row = tasks.get_task(request, task_id)
        return JsonResponse({'ok': True, 'item': draft_json(own_draft(request, row)), 'abilities': {'canWrite': tasks.policy.abilities(request, row)['canSaveDraft']}})
    payload = tasks.body(request)
    check_keys(payload, ['text', 'expectedRevision', 'taskRevision'], ['expectedRevision', 'taskRevision'] + (['text'] if request.method == 'PATCH' else []))
    text = text_value(payload.get('text', ''), True) if request.method == 'PATCH' else ''
    with transaction.atomic():
        row = tasks.locked_task(request, task_id)
        tasks.policy.require(request, row, 'canSaveDraft')
        tasks.version(row, {'expectedRevision': payload['taskRevision']})
        tasks.editable(row)
        item = own_draft(request, row)
        check_draft_revision(item, payload['expectedRevision'])
        if item:
            item.text = text
            item.revision += 1
            touch_audit(item, request)
            item.save()
        else:
            item = PresalesTaskDraft.objects.create(task=row, user_id=request.auth_user_id, text=text, **create_audit_fields(request))
        return JsonResponse({'ok': True, 'item': draft_json(item)})


def save_submission(request, row, payload, snapshot):
    """Called inside the task transition transaction, before creating its review."""
    if 'submissionText' not in payload:
        return
    text = text_value(payload['submissionText']).strip()
    item = own_draft(request, row)
    check_draft_revision(item, payload.get('draftRevision'))
    token = request_key(payload.get('submissionRequestKey'))
    comment = PresalesTaskComment.objects.create(task=row, text=text, kind='submission', request_key=token,
                author_name=getattr(request, 'auth_user_name', '') or request.auth_user_id, **create_audit_fields(request))
    snapshot['submissionText'] = text
    snapshot['submissionCommentId'] = comment.pk
    if item:
        item.text = ''
        item.revision += 1
        touch_audit(item, request)
        item.save()
