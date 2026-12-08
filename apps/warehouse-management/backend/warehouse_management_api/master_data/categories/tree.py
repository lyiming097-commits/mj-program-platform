"""One taxonomy snapshot per representation; prefix queries follow immutable codes."""
from django.db.models import Q, F
from django.db.models.functions import Coalesce
from ...application.errors import DomainError
from .models import MaterialCategory


def catalog():
    return {row.pk: row for row in MaterialCategory.objects.all()}


def category_name(material_path=''):
    prefix = material_path + '__' if material_path else ''
    return Coalesce(F(prefix + 'category_node__name'), F(prefix + 'category'))


def ancestors(node, nodes):
    result, seen = [], set()
    while node is not None:
        if node.pk in seen:
            raise DomainError('分类关系存在循环', code='CATEGORY_CYCLE')
        seen.add(node.pk)
        result.append(node)
        node = nodes.get(node.parent_id)
    return list(reversed(result))


def metadata(node, nodes):
    if node is None:
        return {'categoryId': None, 'categoryCode': '', 'categoryPath': ''}
    path = ancestors(node, nodes)
    return {'categoryId': str(node.pk), 'categoryCode': node.code, 'categoryPath': ' / '.join(item.name for item in path)}


def effective(node, nodes=None):
    return all(row.status == '启用' for row in ancestors(node, nodes if nodes is not None else catalog()))


def require_active(value):
    try:
        if not str(value).isascii() or not str(value).isdigit() or not 0 < int(value) < 2**63:
            raise ValueError()
        node = MaterialCategory.objects.get(pk=value)
    except (ValueError, TypeError, MaterialCategory.DoesNotExist):
        raise DomainError('请选择有效的物料分类', code='CATEGORY_REQUIRED') from None
    if not effective(node):
        raise DomainError('分类或上级分类已停用，不能新增物料或归类', code='CATEGORY_INACTIVE')
    return node


def boolean(value, default=False):
    if value in (None, ''):
        return default
    if value in (True, 'true', '1', 1):
        return True
    if value in (False, 'false', '0', 0):
        return False
    raise DomainError('分类查询布尔值无效', code='INVALID_FILTER')


def filter_categories(query, params, *, material_path=''):
    node_id, pending = params.get('categoryId'), boolean(params.get('uncategorized'))
    descendants = boolean(params.get('includeDescendants'), True)
    if node_id not in (None, '', 'all') and pending:
        raise DomainError('分类与待归类条件不能同时使用', code='INVALID_FILTER')
    prefix = material_path + '__' if material_path else ''
    if pending:
        return query.filter(**{prefix + 'category_node__isnull': True})
    if node_id not in (None, '', 'all'):
        try:
            if not str(node_id).isascii() or not str(node_id).isdigit() or not 0 < int(node_id) < 2**63:
                raise ValueError()
            node = MaterialCategory.objects.get(pk=node_id)
        except (ValueError, TypeError, MaterialCategory.DoesNotExist):
            raise DomainError('查询分类不存在', code='INVALID_CATEGORY') from None
        condition = Q(**{prefix + 'category_node_id': node.pk})
        if descendants:
            condition |= Q(**{prefix + 'category_node__code__startswith': node.code + '.'})
        query = query.filter(condition)
    return query
