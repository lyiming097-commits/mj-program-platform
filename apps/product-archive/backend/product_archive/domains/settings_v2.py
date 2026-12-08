"""Frozen data migration for module fields and removal of fallback categories.

The compatibility API retains its stable category IDs, keys and four-element
paths (module + three categories). Historical product snapshots are preserved.
"""
from copy import deepcopy
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db.models import F
from django.utils import timezone

from . import DOMAIN_MODULES

DEFAULT_NAME = '默认分类'


def category_plan(rows):
    """Map fallback nodes to the first ordinary sibling, otherwise the parent."""
    rows = [deepcopy(row) for row in rows]
    children = {}
    for row in sorted(rows, key=lambda row: (row['sort_order'], row['id'])):
        children.setdefault(row['parent_id'], []).append(row)
    mapping, kept, siblings = {}, {}, {}

    def visit(parent, target_parent):
        source = children.get(parent, [])
        ordinary = [row for row in source if row['name'] != DEFAULT_NAME]
        fallback = [row for row in source if row['name'] == DEFAULT_NAME]
        for row in ordinary:
            # Match category validation's case-insensitive sibling identity so
            # merging branches cannot leave a tree that later saves reject.
            identity = (target_parent, row['name'].casefold())
            target = siblings.get(identity)
            if target is None:
                target = row['id']
                row['parent_id'] = target_parent
                row['level'] = kept[target_parent]['level'] + 1 if target_parent else 1
                row['sort_order'] = sum(item['parent_id'] == target_parent for item in kept.values())
                kept[target] = row
                siblings[identity] = target
            mapping[row['id']] = target
        for row in ordinary:
            visit(row['id'], mapping[row['id']])
        target = mapping[ordinary[0]['id']] if ordinary else target_parent
        for row in fallback:
            if target is None:
                raise ValueError('默认分类没有可接收数据的产品域或分类')
            mapping[row['id']] = target
            visit(row['id'], target)

    visit(None, None)
    if len(mapping) != len(rows):
        raise ValueError('分类树存在孤立节点或循环，不能迁移')
    return mapping, kept


def merged_media(target, sources):
    result = deepcopy(target.get('introduction_media') or {})
    videos = result.get('videos') if isinstance(result.get('videos'), list) else [result['video']] if result.get('video') else []
    files = result.get('files') or []
    for source in sources:
        media = source.get('introduction_media') or {}
        source_videos = media.get('videos') if isinstance(media.get('videos'), list) else [media['video']] if media.get('video') else []
        for destination, items in ((videos, source_videos), (files, media.get('files') or [])):
            for original in items:
                item = deepcopy(original)
                item.setdefault('storageCategoryId', source['id'])
                existing = next((value for value in destination if value.get('id') == item.get('id')), None)
                if existing and existing.get('path') != item.get('path'):
                    raise ValueError('分类介绍资料编号冲突，不能合并')
                if not existing:
                    destination.append(item)
    if videos or files or result:
        result.update(video=None, videos=videos, files=files)
    return result


def migrate_domain(apps, alias):
    get = lambda name: apps.get_model('product_archive', 'ProductArchive' + name).objects.using(alias)
    categories, products = get('Category'), get('Product')
    originals = list(categories.order_by('level', 'sort_order', 'id').values())
    mapping, kept = category_plan(originals)
    by_id = {row['id']: row for row in originals}
    now = timezone.now()

    def path(row_id, source):
        result = []
        while row_id is not None:
            row = source[row_id]
            result.insert(0, row['name'])
            row_id = row['parent_id']
        return result

    old_paths = {tuple(path(row['id'], by_id)): row['id'] for row in originals}
    for row in kept.values():
        sources = [source for source in originals if mapping[source['id']] == row['id'] and source['id'] != row['id']]
        media = merged_media(row, sources)
        if any(row[key] != by_id[row['id']][key] for key in ('parent_id', 'level', 'sort_order')) or media != by_id[row['id']]['introduction_media']:
            categories.filter(pk=row['id']).update(parent_id=row['parent_id'], level=row['level'], sort_order=row['sort_order'], introduction_media=media, updated_at=now)

    moved = 0
    for product in products.order_by('pk').iterator():
        original_id = product.category_node_id
        if original_id is None:
            old_path = tuple(value for value in (product.product_domain, product.level_two, product.category, product.level_four) if value)
            original_id = old_paths.get(old_path)
        if original_id not in mapping:
            if DEFAULT_NAME in (product.product_domain, product.level_two, product.category, product.level_four):
                raise ValueError(f'产品 {product.pk} 的默认分类路径无法解析')
            continue
        target_id = mapping[original_id]
        values = path(target_id, kept)
        values += [''] * (4 - len(values))
        current_values = [product.product_domain, product.level_two, product.category, product.level_four]
        if target_id == original_id and current_values == values:
            continue
        before = dict(zip(('productDomain', 'levelTwo', 'category', 'levelFour'), (product.product_domain, product.level_two, product.category, product.level_four)))
        after = dict(zip(before, values))
        payload = deepcopy(product.payload or {})
        payload.update(after)
        products.filter(pk=product.pk).update(product_domain=values[0], level_two=values[1], category=values[2], level_four=values[3], category_node_id=target_id, payload=payload, updated_at=now)
        get('History').create(code='CATEGORY-MIGRATE-' + uuid4().hex, target_type='product', target_id=str(product.pk), action='取消默认分类并迁移归属', operator='系统迁移', time_text=now.astimezone(ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M:%S'), payload={'productDomain': product.product_domain, 'before': before, 'after': after, 'migration': '0096_module_settings'})
        moved += 1

    # Children have already been reparented; remove deepest fallback nodes first.
    for row in sorted(originals, key=lambda item: item['level'], reverse=True):
        if row['id'] not in kept:
            categories.filter(pk=row['id']).delete()

    def serialize(parent_id=None):
        result = []
        for row in sorted((row for row in kept.values() if row['parent_id'] == parent_id), key=lambda row: (row['sort_order'], row['id'])):
            item = {'id': row['key'], 'name': row['name']}
            children_rows = serialize(row['id'])
            if row['level'] < 3 or children_rows:
                item['children'] = children_rows
            result.append(item)
        return result

    get('CategoryTree').update_or_create(key='default', defaults={'items': serialize()})
    # An absent domain override means all defined fields are enabled. Keep the
    # field ACL and retired custom-field definitions exactly as configured.
    get('DomainFieldConfig').update_or_create(key='default', defaults={'items': {}})
    labels = {'一级分类': '产品域', '二级分类': '一级分类', '三级分类': '二级分类', '四级分类': '三级分类'}
    for field in get('FieldDefinition').all():
        if field.label in labels:
            get('FieldDefinition').filter(pk=field.pk).update(label=labels[field.label], updated_at=now)
    get('ConfigurationRevision').all().update(revision=F('revision') + 1, updated_at=now)
    return {'removedCategories': len(originals) - len(kept), 'movedProducts': moved}


def install(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != 'postgresql':
        return
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_xact_lock(1346454593, 1)')
        cursor.execute('SHOW search_path')
        original_path = cursor.fetchone()[0]
        try:
            for _, _, schema in DOMAIN_MODULES:
                cursor.execute('SELECT set_config(\'search_path\', %s, true)', [f'{schema}, pa_shared, public'])
                migrate_domain(apps, connection.alias)
        finally:
            cursor.execute('SELECT set_config(\'search_path\', %s, true)', [original_path])
