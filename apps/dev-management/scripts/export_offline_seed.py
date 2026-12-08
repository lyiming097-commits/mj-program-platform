"""Read-only full business snapshot; execute in the development-management service.

No sampling, anonymisation or database writes. Binary storage is read-only.
All rows are counted in the same PostgreSQL REPEATABLE READ, READ ONLY transaction.
Cross-service organisation/catalog snapshots retain their own source revisions.
"""
import json
import base64
import hashlib
from datetime import datetime, timezone
from django.apps import apps
from django.db import transaction, connection
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import Count
from types import SimpleNamespace
from dev_management_api.projects.models import DevelopmentProject
from dev_management_api.projects.serializers import ProjectDetailSerializer
from dev_management_api.requirements.models import DevelopmentRequirement
from dev_management_api.requirements.serializers import RequirementDetailSerializer
from dev_management_api.software_defects.models import SoftwareDefect
from dev_management_api.software_defects.serializers import SoftwareDefectDetailSerializer
from dev_management_api.tasks.models import ProjectTask
from dev_management_api.tasks.serializers import TaskDetailSerializer
from dev_management_api.templates.models import ProjectTemplate
from dev_management_api.templates.serializers import TemplateSerializer
from dev_management_api.versions.models import VersionBranch, VersionLog
from dev_management_api.versions.serializers import BranchSerializer, VersionSerializer
from dev_management_api.catalogs.models import CustomProductTree
from dev_management_api.catalogs.serializers import CustomProductTreeDetailSerializer
from dev_management_api.audit.models import AuditLog
from dev_management_api.audit.serializers import AuditLogDetailSerializer
from dev_management_api.requirements.statistics import statistics_queryset, statistics_items
from dev_management_api.platform_api.services import metadata_snapshot
from dev_management_api.shared.integrations.org_client import get_auth_organization_snapshot
from dev_management_api.catalogs.product_archive_client import fetch_product_catalog

MAX_EMBEDDED_ATTACHMENT_BYTES = 100 * 1024 * 1024


def camel(name):
    head, *tail = name.split('_')
    return head + ''.join(part.title() for part in tail)


def export():
    started = datetime.now(timezone.utc).isoformat()
    departments, people, org_revision = get_auth_organization_snapshot()
    catalog = fetch_product_catalog()
    if not isinstance(catalog.get('items'), list) or not catalog.get('generation'):
        raise RuntimeError('Complete pinned product catalog unavailable')
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            cursor.execute('SELECT txid_current_snapshot()::text, transaction_timestamp()')
            db_snapshot, db_time = cursor.fetchone()
        # Archive all app-owned model rows, including deleted history. Storage keys and
        # upload/session transport identifiers are deliberately outside the business export.
        tables, table_counts = {}, {}
        for model in apps.get_app_config('dev_management_api').get_models():
            fields = [f.attname for f in model._meta.concrete_fields
                      if f.attname not in {'storage_key', 'url', 'session_id'} and not f.attname.endswith('storage_key')]
            if model.__name__ != 'Attachment':
                fields = [f.attname for f in model._meta.concrete_fields if f.attname != 'session_id' and not f.attname.endswith('storage_key')]
            manager = getattr(model, 'all_objects', model._base_manager)
            rows = list(manager.order_by(model._meta.pk.name).values(*fields))
            expected = manager.count()
            if len(rows) != expected:
                raise RuntimeError('Incomplete table: ' + model.__name__)
            tables[model.__name__] = [{camel(k): v for k, v in row.items()} for row in rows]
            table_counts[model.__name__] = expected
        data = {'archive': tables, 'people': people, 'departments': departments,
                'orgRevision': org_revision, 'catalog': catalog, 'products': catalog['items'],
                'metadata': metadata_snapshot()}
        def serialize(key, model, serializer, **extra):
            qs = model.objects.order_by('pk')
            if any(f.name == 'deleted_at' for f in model._meta.fields):
                qs = qs.filter(deleted_at__isnull=True)
            result = list(serializer(qs, many=True, **extra).data)
            if len(result) != qs.count():
                raise RuntimeError('Incomplete live data: ' + key)
            data[key] = result
        serialize('projects', DevelopmentProject, ProjectDetailSerializer)
        serialize('requirements', DevelopmentRequirement, RequirementDetailSerializer)
        serialize('software', SoftwareDefect, SoftwareDefectDetailSerializer)
        serialize('tasks', ProjectTask, TaskDetailSerializer)
        serialize('templates', ProjectTemplate, TemplateSerializer)
        serialize('versions', VersionLog, VersionSerializer)
        serialize('trees', CustomProductTree, CustomProductTreeDetailSerializer)
        serialize('audit', AuditLog, AuditLogDetailSerializer)
        branches = VersionBranch.objects.filter(deleted_at__isnull=True).order_by('pk').annotate(version_count=Count('logs'))
        data['branches'] = [{**dict(BranchSerializer(b).data), 'defaultMainKind': b.default_main_kind} for b in branches]
        data['statistics'] = statistics_items(statistics_queryset(SimpleNamespace(auth_can_use_system_admin=True)))
        data['binaryAssets'] = []
        from dev_management_api.catalogs.models import CustomProductNode
        from django.core.files.storage import default_storage
        for node in CustomProductNode.objects.exclude(cover_storage_key='').order_by('pk'):
            if node.cover_size_bytes > MAX_EMBEDDED_ATTACHMENT_BYTES:
                continue
            with default_storage.open(node.cover_storage_key, 'rb') as source:
                body = source.read()
            if len(body) != node.cover_size_bytes:
                raise RuntimeError('Cover byte count mismatch: ' + str(node.pk))
            data['binaryAssets'].append({'id': 'custom-cover-'+str(node.pk), 'data': base64.b64encode(body).decode(), 'contentType': node.cover_content_type, 'size': len(body), 'sha256': hashlib.sha256(body).hexdigest()})
        data['snapshot'] = {'mode': 'full-real', 'anonymized': False, 'historicalMaterialAttachmentBytes': False, 'otherAttachmentBytes': False,
                            'maxEmbeddedAttachmentBytes': MAX_EMBEDDED_ATTACHMENT_BYTES,
                            'startedAt': started, 'extractedAt': datetime.now(timezone.utc).isoformat(),
                            'databaseSnapshot': db_snapshot, 'databaseTime': db_time,
                            'orgRevision': org_revision, 'catalogGeneration': catalog['generation'],
                            'tableCounts': table_counts,
                            'counts': {k: len(v) for k, v in data.items() if isinstance(v, list)}}
        return data

print(json.dumps(export(), ensure_ascii=False, cls=DjangoJSONEncoder))
