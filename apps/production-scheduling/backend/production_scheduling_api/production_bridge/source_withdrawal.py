"""Withdraw a received source only before any downstream business is created."""
from types import SimpleNamespace

from django.apps import apps

from ..audit.services import log
from ..shared.errors import require
from ..shared.serializers import record
from ..shared.services import signature, touch
from ..tasks.models import ProductionSource, SourceProduct
from .models import ProductionSourceBinding


def require_active(external_id):
    binding = ProductionSourceBinding.objects.select_related('product__task').filter(
        external_id=external_id).first()
    require(not binding or binding.product.task.status not in {'cancelled', 'archived'},
            '该生产来源已撤回或归档，不能重新同步或下达', code='SOURCE_WITHDRAWN', status=409)


def inspect_source(data):
    binding = ProductionSourceBinding.objects.select_related('product__task').filter(
        external_id=data['externalId']).first()
    require(binding is not None, '来源尚未接收，不能确认撤回', code='SOURCE_NOT_FOUND', status=404)
    require(data['sourceApp'] == 'procurement-management'
            and binding.revision == data['sourceRevision']
            and binding.signature == data['sourceSignature'],
            '来源版本或签名已变化，请重新核验', code='SOURCE_REVISION_CONFLICT', status=409)
    product, source = binding.product, binding.product.task
    references = {}
    # Every downstream chain starts at a source/product or an incoming batch.
    # Include cancelled/draft records: their history must not be silently reset.
    for model in apps.get_app_config('production_scheduling_api').get_models():
        for field in model._meta.concrete_fields:
            target = field.remote_field.model if field.is_relation else None
            if target not in (ProductionSource, SourceProduct):
                continue
            query = model.objects.filter(**{field.attname: source.pk if target is ProductionSource else product.pk})
            if model is SourceProduct:
                query = query.exclude(pk=product.pk)
            if model is ProductionSourceBinding:
                query = query.exclude(pk=binding.pk)
            ids = list(query.order_by('pk').values_list('pk', flat=True)[:101])
            if ids:
                references[model._meta.model_name + '.' + field.name] = {
                    'count': query.count(), 'ids': [str(x) for x in ids]}
    batches = list(binding.batches.order_by('pk').values_list('pk', flat=True))
    if batches:
        references['incomingBatches'] = {'count': len(batches), 'ids': [str(x) for x in batches]}
    snapshot = {'binding': record(binding), 'source': record(source), 'product': record(product),
                'revisions': [record(x) for x in binding.revisions.order_by('revision')],
                'references': references}
    return {'externalId': binding.external_id, 'sourceRevision': binding.revision,
            'sourceSignature': binding.signature, 'status': source.status,
            'canWithdraw': not references and source.status == 'running',
            'fingerprint': signature(snapshot), 'snapshot': snapshot}


def withdraw_source(data):
    # dispatch holds the shared execution mutex and workspace ledger lock.
    before = inspect_source(data)
    require(before['fingerprint'] == data['expectedFingerprint'],
            '来源或关联记录已变化，请重新核验', code='VERSION_CONFLICT', status=409)
    require(before['canWithdraw'], '来源已有后续业务记录或不处于可撤回状态',
            code='EXECUTION_LOCKED', status=409)
    binding = ProductionSourceBinding.objects.select_for_update().get(external_id=data['externalId'])
    source = ProductionSource.objects.select_for_update().get(pk=binding.product.task_id)
    ctx = SimpleNamespace(user_id=data['actor']['userId'],
                          actor_user_id=data['actor'].get('actorUserId', data['actor']['userId']),
                          is_proxy=data['actor'].get('actorUserId', data['actor']['userId']) != data['actor']['userId'])
    source.status = 'cancelled'
    touch(source, ctx)
    touch(binding, ctx)
    result = {'operationId': str(data['operationId']), 'externalId': binding.external_id,
              'sourceRevision': binding.revision, 'sourceSignature': binding.signature,
              'status': 'cancelled', 'beforeFingerprint': before['fingerprint'],
              'sourceId': str(source.pk), 'sourceVersion': str(source.row_version)}
    log(ctx, source, 'production_source_withdraw', {**result, 'reason': data['reason'],
                                                  'before': before['snapshot']})
    return result
