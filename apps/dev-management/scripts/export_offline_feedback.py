"""Read-only feedback export with attachment metadata and associations."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from django.db import transaction, connection
from django.core.serializers.json import DjangoJSONEncoder
from feedback_api import models as m
from feedback_api.suggestion_views import _serialize, _query
request = SimpleNamespace(auth_user_id='', auth_user_name='', auth_can_use_system_admin=False)
with transaction.atomic():
    with connection.cursor() as cursor:
        cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        cursor.execute('SELECT txid_current_snapshot()::text')
        snapshot = cursor.fetchone()[0]
    rows = list(_query('dev-management').order_by('pk'))
    items = [_serialize(request, row, detail=True) for row in rows]
    archive = {}
    for name, qs in [('SoftwareSuggestion', m.SoftwareSuggestion.objects.filter(app_id='dev-management')),
        ('SoftwareSuggestionComment', m.SoftwareSuggestionComment.objects.filter(suggestion__app_id='dev-management')),
        ('SoftwareSuggestionFollow', m.SoftwareSuggestionFollow.objects.filter(suggestion__app_id='dev-management')),
        ('SoftwareSuggestionAttachment', m.SoftwareSuggestionAttachment.objects.filter(suggestion__app_id='dev-management')),
        ('FeedbackItem', m.FeedbackItem.objects.filter(pk__in=[r.task_id for r in rows if r.task_id])),
        ('FeedbackProcessRecord', m.FeedbackProcessRecord.objects.filter(item_id__in=[r.task_id for r in rows if r.task_id]))]:
        fields=[f.attname for f in qs.model._meta.concrete_fields if f.attname not in {'storage_key','url','session_id'}]
        values=list(qs.order_by('pk').values(*fields))
        if len(values)!=qs.count(): raise RuntimeError('Incomplete scoped feedback export')
        archive[name]=values
    print(json.dumps({'items':items,'archive':archive,'extractedAt':datetime.now(timezone.utc).isoformat(),
                     'databaseSnapshot':snapshot,'counts':{k:len(v) for k,v in archive.items()}},ensure_ascii=False,cls=DjangoJSONEncoder))
