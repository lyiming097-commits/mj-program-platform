"""Authorized purchase-line paging, global tabs/candidates and stable exports."""
import json
import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer
from ..shared.errors import require
from ..catalogs.models import Ledger
from ..workbench.list_rules import filter_matches, natural_key, text, group_metadata
from .projection import rows

TABS = [("follow","待跟进"),("all","全部采购"),("todayExpected","今日应到"),("todayActual","今日实到"),("remaining","未到齐"),("delayed","延期关注"),("pendingInspection","待验货"),("inspection","验货异常"),("returns","退货处理"),("completed","已完成")]
FIELDS = dict(id="采购单 / 货品", supplier="供应商", buyer="采购负责人", category="货品分类", received="到货进度", due="计划与预计到货", inspection="仓库验货", purpose="采购用途 / 关联任务", note="延期原因 / 跟进备注", action="操作", taskId="关联任务")
DEFINITIONS = {k:{"type":"select" if k in ["supplier","buyer","category","purpose"] else "date" if k == "due" else "text"} for k in FIELDS}

class QueryInput(StrictSerializer):
    kind = s.ChoiceField(choices=["all", "purchase", "outsource"], default="all")
    ledgerId = s.UUIDField(allow_null=True, default=None)
    page = s.IntegerField(min_value=1, default=1)
    pageSize = s.ChoiceField(choices=[20,50,100], default=20)
    status = s.ChoiceField(choices=[k for k,_ in TABS], default="follow")
    q = s.CharField(max_length=1000, allow_blank=True, default="")
    filters = s.JSONField(default=dict)
    scope = s.ChoiceField(choices=["all","mine"], default="all")
    group = s.ChoiceField(choices=["","supplier","taskId","category"], default="")
    sort = s.ChoiceField(choices=["risk","expectedDate","supplier"], default="risk")
    timeZone = s.CharField(default="Asia/Shanghai", max_length=100)
    field = s.ChoiceField(choices=["",*FIELDS], default="")
    optionQuery = s.CharField(max_length=1000, allow_blank=True, default="")
    optionPage = s.IntegerField(min_value=1, default=1)
    columns = s.ListField(child=s.ChoiceField(choices=list(FIELDS)), max_length=30, default=list)

    def validate(self, attrs):
        if not isinstance(attrs["filters"],dict) or len(json.dumps(attrs["filters"])) > 100000 or set(attrs["filters"]) - set(FIELDS):
            raise s.ValidationError({"filters":"筛选字段无效"})
        try:
            ZoneInfo(attrs["timeZone"])
        except (ValueError, ZoneInfoNotFoundError):
            raise s.ValidationError({"timeZone":"显示时区无效"})
        return attrs

def matches(row, tab):
    return {"all":True,"follow":not row["done"],"todayExpected":row["todayExpected"],"todayActual":row["todayActual"],"remaining":row["remaining"] > 0,"delayed":row["delayed"],"pendingInspection":row["pendingInspection"] > 0,"inspection":row["unresolved"] > 0,"returns":bool(row["openReturns"]),"completed":row["done"]}[tab]

def display(row):
    exact, unit = row['warehouseExact'], row['unit']
    outsourcing = row['kind'] == 'outsource'
    received = f'{exact["received"]} / {row["quantity"]} {unit} '
    received += (('未回 ' if outsourcing else '未到 ') + exact['remaining']) if row['remaining'] else ('已回齐' if outsourcing else '已到齐')
    if outsourcing:
        percent = min(100, math.floor(row['received'] / float(row['quantity']) * 100 + .5))
        received += (' 今日有回库' if row['todayActual'] else ' 累计回库') + f' · {percent}%'
    if row['warehouseAsOf']:
        received += ' 来源时间 ' + row['warehouseAsOf']
    inspection = f'合格入库 {exact["stored"]} {unit}'
    if row['pendingInspection']:
        inspection += f' 待验 {exact["pendingInspection"]} {unit}'
    if row['abnormalQty']:
        inspection += (' 损坏 ' if row['quality'] == 'damaged' else ' 异常 ') + exact['abnormalQty'] + ' ' + unit
    elif not row['received']:
        inspection += ' 待到货后验收'
    elif not row['inspectionApplicable']:
        inspection += ' 委外未提供质检事实'
    elif not row['pendingInspection']:
        inspection += ' 仓库已检验'
    if row['openReturns']:
        from decimal import Decimal
        returned = sum((Decimal(r['quantity']) for r in row['openReturns']), Decimal(0))
        inspection += f' 退货 {format(returned.normalize(), "f")} {unit}'
    note = f'{row["delayReason"]} {row["note"]}'
    if not row['delayReason'] and not row['note']:
        note += '待补充延期原因' if row['late'] or row['predictedLate'] else '填写跟进备注'
    if row['nextFollowDate']:
        note += ' 下次跟进 ' + row['nextFollowDate']
    return {**row, "id":" ".join(str(row.get(k) or "") for k in ["number","name","code","model"]), "received":received,
            "inspection":inspection, "purpose":f'{row["purpose"]} {row["taskLabel"]}', "note":note, "action":""}

def read(ctx, params):
    from django.db import connection
    if connection.vendor != 'postgresql':
        from .reference import read_reference
        return read_reference(ctx, params)
    from .sql_query import read_page
    return read_page(ctx, params), None, None
