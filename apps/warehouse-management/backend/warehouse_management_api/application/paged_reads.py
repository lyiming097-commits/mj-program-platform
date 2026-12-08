"""Lazy projections: count/filter/order in SQL, construct only requested rows."""
import json
import re
from functools import cmp_to_key
from decimal import Decimal

from .errors import DomainError


class ProjectedRows:
    def __init__(self, queryset, project):
        self.queryset, self.project = queryset, project

    def __len__(self):
        return self.queryset.count()

    def __getitem__(self, key):
        if isinstance(key, slice):
            return [self.project(row) for row in self.queryset[key]]
        return self.project(self.queryset[key])

    def __iter__(self):
        return (self.project(row) for row in self.queryset.iterator(chunk_size=200))


def query_filters(value):
    if not value:
        return {}
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        raise DomainError('筛选条件格式错误', code='INVALID_FILTER') from None
    if not isinstance(parsed, dict):
        raise DomainError('筛选条件格式错误', code='INVALID_FILTER')
    return parsed


STAGES = ['待收货', '待入库', '部分收货', '待质检', '待确认库位', '待上架', '待完成入库',
          '部分入库', '待退供应商', '待退货', '已下推采购', '已入库', '已完成', '已结案', '作废']


def natural_key(value, text_ranks=None):
    return tuple((0, int(part)) if part.isdigit() else (1, text_ranks[part.casefold()] if text_ranks is not None else part.casefold().encode('gb18030',errors='replace'))
                 for part in re.split(r'(\d+)', str(value)))


def sort_identities(rows, sort='date-desc', *, extra_fields=()):
    field, _, order = sort.rpartition('-')
    if field not in {'number', 'date', 'postedAt', 'status', 'source', 'party', 'owner', *extra_fields} or order not in {'asc', 'desc'}:
        raise DomainError('排序条件无效', code='INVALID_FILTER')
    ranks=None
    from django.db import connection
    if connection.vendor=='postgresql' and rows:
        # Reuse PostgreSQL's installed ICU collation; no extension, table or
        # persistent business cache. Numeric segments retain natural ordering.
        parts={part.casefold() for row in rows for part in re.split(r'(\d+)',str(row.get(field) or '')) if not part.isdigit()}
        with connection.cursor() as cursor:
            cursor.execute('SELECT value FROM unnest(%s::text[]) AS t(value) ORDER BY value COLLATE "zh-Hans-x-icu"', [list(parts)])
            ranks={value:index for index,(value,) in enumerate(cursor.fetchall())}
    def compare(a, b):
        av, bv = a.get(field), b.get(field)
        missing_a, missing_b = av is None or av == '', bv is None or bv == ''
        if missing_a or missing_b:
            result = missing_a - missing_b
        elif isinstance(av, (int, float, Decimal)) and isinstance(bv, (int, float, Decimal)):
            result = ((av > bv) - (av < bv)) * (-1 if order == 'desc' else 1)
        else:
            ak, bk = natural_key(av,ranks), natural_key(bv,ranks)
            if field == 'status':
                ak = (STAGES.index(av) if av in STAGES else len(STAGES), ak)
                bk = (STAGES.index(bv) if bv in STAGES else len(STAGES), bk)
            result = ((ak > bk) - (ak < bk)) * (-1 if order == 'desc' else 1)
        return result or ((a['recordKey'] > b['recordKey']) - (a['recordKey'] < b['recordKey']))
    return sorted(rows, key=cmp_to_key(compare))
