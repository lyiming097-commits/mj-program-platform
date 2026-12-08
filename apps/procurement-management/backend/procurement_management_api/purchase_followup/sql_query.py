"""PostgreSQL purchase-line collection. Projection is bounded by page/chunk size.

Identifiers come exclusively from the allowlists below; all user data is bound.
The authorized order subquery is shared with the existing detail entry point.
"""
import json
import math
import re
from contextlib import contextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo
from django.db import connection, transaction
from django.utils import timezone
from ..access.permissions import visible_purchases
from ..catalogs.models import Ledger
from ..settings.resolver import effective_data, settings_read_scope
from ..shared.errors import require
from ..prototype_seed.common import SOURCE
from .projection import rows
from .query import TABS, DEFINITIONS

STRIP_CHARS = ''.join(chr(i) for i in range(0x3100) if chr(i).isspace())
COLLATION = '"procurement_zh_numeric"'

# Order-level compatibility facts are evaluated in sets (including off-page lines).
ORDER_FACTS = """
, line_stats AS (
 SELECT l.order_id,count(*) n,bool_or(l.row_version<>1) changed FROM purchase_order_lines l
 JOIN orders o ON o.id=l.order_id GROUP BY l.order_id
), follow_counts AS (
 SELECT f.order_id,count(*) n FROM arrival_followups f JOIN orders o ON o.id=f.order_id GROUP BY f.order_id
), changed_feedback AS (
 SELECT DISTINCT l.order_id FROM warehouse_feedbacks f JOIN purchase_order_lines l ON l.id=f.order_line_id
 JOIN orders o ON o.id=l.order_id WHERE f.source_revision>1
), changed_returns AS (
 SELECT DISTINCT r.order_id FROM return_requests r JOIN orders o ON o.id=r.order_id
 WHERE r.created_by_user_id<>'prototype-seed:v2.3' OR r.row_version<>1
), order_data AS (
 SELECT o.*,s.n line_count,CASE WHEN o.row_version=1 AND o.header->>'source'=%(prototype_source)s
 AND NOT s.changed AND coalesce(fc.n,0)=1 AND cf.order_id IS NULL AND cr.order_id IS NULL
 THEN coalesce(o.header->'prototype','{}'::jsonb) ELSE '{}'::jsonb END prototype
 FROM orders o JOIN line_stats s ON s.order_id=o.id LEFT JOIN follow_counts fc ON fc.order_id=o.id
 LEFT JOIN changed_feedback cf ON cf.order_id=o.id LEFT JOIN changed_returns cr ON cr.order_id=o.id
)
"""

FACTS = """
, latest_follow AS (
 SELECT DISTINCT ON(f.order_line_id) f.order_line_id,f.expected_arrival_date,f.next_followup_date,f.delay_reason
 FROM arrival_followups f JOIN orders o ON o.id=f.order_id ORDER BY f.order_line_id,f.created_at DESC,f.id DESC
), latest_resolution AS (
 SELECT DISTINCT ON(r.return_id) r.return_id,r.method FROM return_resolutions r
 JOIN return_requests rr ON rr.id=r.return_id JOIN orders o ON o.id=rr.order_id
 ORDER BY r.return_id,r.created_at DESC,r.id DESC
), return_totals AS (
 SELECT r.order_line_id,count(*) FILTER(WHERE r.status NOT IN ('completed','cancelled')) open_count,
 coalesce(sum(r.quantity) FILTER(WHERE r.status NOT IN ('completed','cancelled')),0) open_quantity,
 coalesce(sum(r.quantity) FILTER(WHERE r.status<>'cancelled'),0) requested,
 coalesce(sum(r.quantity) FILTER(WHERE r.status='completed' AND lr.method='refund'),0) refunded
 FROM return_requests r JOIN orders o ON o.id=r.order_id LEFT JOIN latest_resolution lr ON lr.return_id=r.id
 GROUP BY r.order_line_id
), allocations AS (
 SELECT a.order_line_id,(array_agg(a.task_id::text ORDER BY a.created_at,a.id))[1] task_id,
 string_agg(t.title,' / ' ORDER BY a.created_at,a.id) task_label,
 min(coalesce(t.confirmed_delivery_date,t.required_delivery_date)) deadline
 FROM purchase_allocations a JOIN orders o ON o.id=a.order_id JOIN procurement_tasks t ON t.id=a.task_id
 GROUP BY a.order_line_id
), raw AS (
 SELECT l.id,l.order_id,l.ledger_id,l.item_id,l.item_code code,l.item_name name,l.model,l.unit,l.quantity,
 l.unit_price price,l.line_amount amount,o.number,o.status,o.kind,o.note,o.line_count,o.prototype,
 coalesce(nullif(o.header->'supplierSnapshot'->>'name',''),s.name,'') supplier,
 coalesce(nullif(o.prototype->>'buyer',''),%(people)s::jsonb->>o.buyer_user_id,o.buyer_user_id) buyer,
 coalesce(nullif(o.prototype->>'category',''),'物料') category,
 CASE o.purpose WHEN 'task' THEN '任务采购' WHEN 'stock' THEN '滚动备库' WHEN 'independent' THEN '独立采购' ELSE '' END purpose,
 coalesce(a.task_id,'') task_id,coalesce(a.task_label,nullif(o.prototype->>'taskLabel',''),o.prototype->>'task','') task_label,
 coalesce(nullif(o.prototype->>'quality',''),'') quality,
 coalesce(nullif(o.prototype->>'source',''),CASE WHEN a.task_id IS NULL THEN '手动新增' ELSE '任务生成' END) source,
 coalesce(l.required_date,CASE WHEN o.line_count=1 THEN o.required_date END) due,
 coalesce(l.required_date,o.required_date) timing_due,f.expected_arrival_date follow_expected,
 f.next_followup_date,coalesce(f.delay_reason,'') delay_reason,
 coalesce(w.received_quantity,0) received,coalesce(w.qualified_quantity,0) stored,
 coalesce(w.abnormal_quantity,0) abnormal,
 CASE WHEN o.kind='outsource' THEN 0 ELSE greatest(0,coalesce(w.received_quantity-w.inspected_quantity,0)) END pending,
 coalesce((w.source_snapshot->>'returnedPostedQuantity')::numeric,0)+coalesce((w.source_snapshot->>'returnedUnpostedQuantity')::numeric,0) returned,
 coalesce(rt.refunded,0) refunded,coalesce(rt.open_count,0) open_count,coalesce(rt.open_quantity,0) open_quantity,w.as_of warehouse_as_of,a.deadline,
 CASE WHEN w.id IS NOT NULL AND pub.order_id IS NULL THEN greatest(0,least(w.received_quantity,w.abnormal_quantity)-coalesce(rt.requested,0)) ELSE 0 END return_available,
 CASE WHEN o.prototype<>'{}'::jsonb AND pub.order_id IS NULL THEN coalesce(o.prototype->>'actualDate','')
 ELSE coalesce((SELECT max(d->>'documentDate') FROM jsonb_array_elements(coalesce(w.source_snapshot->'documents','[]'::jsonb)) d
 WHERE d->'active' IS DISTINCT FROM 'false'::jsonb AND coalesce((d->>'receivedQuantity')::numeric,0)>0),'') END actual_date
 FROM purchase_order_lines l JOIN order_data o ON o.id=l.order_id
 LEFT JOIN supplier_ledger_profiles sp ON sp.id=o.supplier_profile_id LEFT JOIN suppliers s ON s.id=sp.supplier_id
 LEFT JOIN latest_follow f ON f.order_line_id=l.id LEFT JOIN warehouse_feedbacks w ON w.order_line_id=l.id AND w.is_current
 LEFT JOIN return_totals rt ON rt.order_line_id=l.id LEFT JOIN allocations a ON a.order_line_id=l.id
 LEFT JOIN warehouse_publications pub ON pub.order_id=o.id
), quantities AS (
 SELECT *,greatest(0,quantity-received+returned) remaining,greatest(0,abnormal-refunded) unresolved,
 coalesce(follow_expected,due) expected_date,
 CASE WHEN timing_due IS NULL OR status='cancelled' OR stored>=quantity THEN 'none'
 WHEN timing_due<%(today)s::date-%(grace)s::int THEN 'overdue' WHEN timing_due<%(today)s::date THEN 'grace'
 WHEN timing_due<=%(today)s::date+%(soon)s::int THEN 'dueSoon' ELSE 'normal' END timing
 FROM raw
), flags AS (
 SELECT *,remaining=0 AND pending=0 AND unresolved=0 AND open_count=0 AND stored+refunded>=quantity done,
 remaining>0 AND timing='overdue' late,
 remaining>0 AND coalesce(expected_date>due,false) predicted,
 remaining>0 AND (coalesce(due=%(today)s::date,false) OR coalesce(expected_date=%(today)s::date,false)) today_expected,
 received>0 AND actual_date=%(today)s::text today_actual
 FROM quantities
), result AS (
 SELECT *,CASE WHEN unresolved>0 THEN 0 WHEN late THEN 1 WHEN open_count>0 THEN 2 WHEN today_expected THEN 3
 WHEN pending>0 THEN 4 WHEN done THEN 9 ELSE 5 END priority,
 CASE WHEN late THEN greatest(0,%(today)s::date-timing_due) ELSE 0 END days_late,
 CASE WHEN done THEN CASE WHEN abnormal>0 THEN '退货已处理' ELSE '合格入库' END
 WHEN unresolved>0 AND quality='damaged' THEN '货物损坏' WHEN unresolved>0 THEN '验货异常' WHEN open_count>0 THEN '退货处理中'
 WHEN late THEN '延期 '||greatest(0,%(today)s::date-timing_due)::text||' 天' WHEN predicted THEN '预计延期'
 WHEN timing='grace' THEN '宽限期' WHEN timing='dueSoon' THEN '临期' WHEN pending>0 THEN '待验货'
 WHEN today_expected THEN '今日应到' WHEN received>0 THEN '部分到货' WHEN status='draft' THEN '待制单' ELSE '待到货' END arrival_status
 FROM flags
)
"""

STATUS = {'all':'TRUE','follow':'NOT done','todayExpected':'today_expected','todayActual':'today_actual',
          'remaining':'remaining>0','delayed':'(late OR predicted)','pendingInspection':'pending>0',
          'inspection':'unresolved>0','returns':'open_count>0','completed':'done'}

WAREHOUSE_TIME = "coalesce(to_char(warehouse_as_of AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS')||CASE WHEN mod(extract(microseconds FROM warehouse_as_of)::int,1000000)=0 THEN '' ELSE to_char(warehouse_as_of AT TIME ZONE 'UTC','.US') END||'+00:00','')"
DISPLAY = {'id':"number||' '||name||' '||code||' '||model",'supplier':'supplier','buyer':'buyer','category':'category',
           'received':"""received::numeric(22,6)::text||' / '||quantity::text||' '||unit||' '||
             CASE WHEN remaining>0 THEN CASE WHEN kind='outsource' THEN '未回 ' ELSE '未到 ' END||remaining::numeric(22,6)::text
             ELSE CASE WHEN kind='outsource' THEN '已回齐' ELSE '已到齐' END END||
             CASE WHEN kind='outsource' THEN CASE WHEN today_actual THEN ' 今日有回库' ELSE ' 累计回库' END||' · '||
               least(100,floor(received/quantity*100+.5))::int::text||chr(37) ELSE '' END||
             CASE WHEN warehouse_as_of IS NOT NULL THEN ' 来源时间 '||"""+WAREHOUSE_TIME+" ELSE '' END",
           'inspection':"""'合格入库 '||stored::numeric(22,6)::text||' '||unit||
             CASE WHEN pending>0 THEN ' 待验 '||pending::numeric(22,6)::text||' '||unit ELSE '' END||
             CASE WHEN abnormal>0 THEN CASE WHEN quality='damaged' THEN ' 损坏 ' ELSE ' 异常 ' END||abnormal::numeric(22,6)::text||' '||unit
             WHEN received=0 THEN ' 待到货后验收' WHEN kind='outsource' THEN ' 委外未提供质检事实'
             WHEN pending=0 THEN ' 仓库已检验' ELSE '' END||
             CASE WHEN open_count>0 THEN ' 退货 '||trim_scale(open_quantity)::text||' '||unit ELSE '' END""",
           'due':"coalesce(due::text,'')",'purpose':'purpose',
           'note':"""delay_reason||' '||note||CASE WHEN delay_reason='' AND note='' THEN
             CASE WHEN late OR predicted THEN '待补充延期原因' ELSE '填写跟进备注' END ELSE '' END||
             CASE WHEN next_followup_date IS NOT NULL THEN ' 下次跟进 '||next_followup_date::text ELSE '' END""",
           'action':"''",'taskId':'task_id'}


@contextmanager
def read_scope():
    outer = connection.in_atomic_block
    with transaction.atomic(), settings_read_scope():
        if not outer:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                cursor.execute('SET LOCAL jit=off')
        yield


def authorized(ctx, params):
    ctx.require_business()
    ledger=params['ledgerId']
    if ledger:
        require(Ledger.objects.filter(pk=ledger,enabled=True).exists(),'账套不存在或已停用')
    orders=visible_purchases(ctx).exclude(status='merged')
    if params['kind'] != 'all':
        orders=orders.filter(kind=params['kind'])
    if ledger:
        orders=orders.filter(ledger_id=ledger)
    sql, args=orders.order_by().values('pk').query.sql_with_params()
    values={'prototype_source':SOURCE,'strip_chars':STRIP_CHARS}
    for i,arg in enumerate(args):
        sql=sql.replace('%s',f'%(auth_{i})s',1); values[f'auth_{i}']=arg
    return f'WITH orders AS (SELECT o.* FROM purchase_orders o WHERE o.id IN ({sql}))',values


def prepare(ctx, params):
    base,values=authorized(ctx,params)
    people={str(p.get('userId')):p.get('name') or p.get('rawName') or str(p.get('userId')) for p in ctx.employees}
    rules=effective_data(params['ledgerId'])['workflow']['reminderRules']
    values.update(people=json.dumps(people),today=timezone.localdate(timezone=ZoneInfo(params['timeZone'])).isoformat(),
                  grace=rules['overdueGraceDays'],soon=rules['dueSoonDays'])
    return base+ORDER_FACTS+FACTS,values,people.get(ctx.user_id,ctx.user_id)


def folded(expression):
    return f"(procurement_casefold(btrim(coalesce(({expression})::text,''),%(strip_chars)s)) COLLATE \"C\")"


def float_text(expression):
    # Python serializes integral floats with .0; PostgreSQL's float output omits it.
    value=f'({expression})::float8::text'
    return f"CASE WHEN position('.' in {value})=0 AND position('e' in {value})=0 THEN {value}||'.0' ELSE {value} END"


def boundary(value, zone):
    value=str(value or '').strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?',value):
        return None
    try:
        if len(value)==10:
            return date.fromisoformat(value)
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        return parsed.astimezone(ZoneInfo(zone)).date() if parsed.tzinfo else parsed.date()
    except ValueError:
        return None


def predicates(params, values, actor):
    clauses=[]
    if params['scope']=='mine':
        values['actor']=actor; clauses.append('buyer=%(actor)s')
    for key,value in params['filters'].items():
        if value in [None,'',False] or isinstance(value,(list,dict)) and not any(v not in [None,''] for v in (value.values() if isinstance(value,dict) else value)):
            continue
        column=DISPLAY[key];bind='filter_'+key
        if key=='due':
            bounds=[value[i] if isinstance(value,list) and len(value)>i else value.get(k,'') if isinstance(value,dict) else '' for i,k in enumerate(['from','to'])]
            dates=[boundary(v,params['timeZone']) if v not in ['',None] else None for v in bounds]
            if any(v not in ['',None] and d is None for v,d in zip(bounds,dates)) or all(dates) and dates[0]>dates[1]:
                clauses.append('FALSE');continue
            clauses.append('due IS NOT NULL')
            for i,op in enumerate(['>=','<=']):
                if dates[i]:
                    values[bind+str(i)]=dates[i];clauses.append(f'due {op} %({bind+str(i)})s::date')
        elif isinstance(value,list):
            values[bind]=[str(v if v is not None else '').strip().casefold() for v in value]
            clauses.append(f'{folded(column)}=ANY(%({bind})s)')
        elif DEFINITIONS[key]['type']=='select':
            values[bind]=str(value).strip().casefold();clauses.append(f'{folded(column)}=%({bind})s')
        else:
            values[bind]=str(value).strip().casefold();clauses.append(f'position(%({bind})s in {folded(column)})>0')
    if params['q'].strip():
        values['search']=params['q'].strip().casefold()
        # Match the old scalar search contract without constructing ORM/JSON display objects.
        search_columns=[DISPLAY['id'],'order_id::text','id::text','ledger_id::text',"coalesce(item_id::text,'None')",'code','name','model','unit','quantity::text','price::text','amount::text','status','supplier','buyer','category',"purpose||' '||task_label",'task_id','task_label',DISPLAY['due'],"coalesce(expected_date::text,'')",'actual_date',"coalesce(next_followup_date::text,'')",'delay_reason',DISPLAY['note'],DISPLAY['received'],DISPLAY['inspection'],'refunded::text','unresolved::text',"coalesce(warehouse_as_of::text,'')",'quality','done::text','late::text','predicted::text','(late OR predicted)::text','today_expected::text','today_actual::text','days_late::text','priority::text','arrival_status','(remaining>0 AND coalesce(coalesce(expected_date,%(today)s::date)>deadline,false))::text','source',"(kind<>'outsource')::text"]
        search_columns += [float_text(c) for c in ['stored','abnormal','pending','remaining','refunded','unresolved']]
        search_columns += ["CASE WHEN return_available=0 THEN '0' ELSE return_available::numeric(22,6)::text END",
            "coalesce(to_char(warehouse_as_of AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS')||CASE WHEN mod(extract(microseconds FROM warehouse_as_of)::int,1000000)=0 THEN '' ELSE to_char(warehouse_as_of AT TIME ZONE 'UTC','.US') END||'+00:00','')"]
        clauses.append('position(%(search)s in '+folded('concat_ws(\' \','+','.join(search_columns)+')')+')>0')
    return ' AND '.join(clauses) or 'TRUE'


def ordering(params):
    parts=[]
    if params['group']:
        col={'supplier':'supplier','taskId':'task_id','category':'category'}[params['group']]
        parts.append(f'coalesce(nullif({col},\'\'),\'未填写\') COLLATE {COLLATION}')
    parts.extend({'risk':['priority','expected_date NULLS LAST'],'expectedDate':['expected_date NULLS LAST','priority'],
                  'supplier':[f'supplier COLLATE {COLLATION}','priority']}[params['sort']])
    return ','.join(parts+['id'])


def execute(sql, values):
    with connection.cursor() as cursor:
        cursor.execute(sql,values)
        names=[c[0] for c in cursor.description]
        return [dict(zip(names,row)) for row in cursor.fetchall()]


def read_page(ctx, params):
    with read_scope():
        base,values,actor=prepare(ctx,params)
        where=predicates(params,values,actor)
        size=params['pageSize']
        values.update(limit=size,offset=(params['page']-1)*size)
        collection=base+f", filtered AS MATERIALIZED (SELECT * FROM result WHERE {where}), selected AS MATERIALIZED (SELECT * FROM filtered WHERE {STATUS[params['status']]})"
        counts=','.join(f'count(*) FILTER(WHERE {STATUS[key]}) AS "{key}"' for key,_ in TABS)
        group_sql="'[]'::json"
        if params['group']:
            col={'supplier':'supplier','taskId':'task_id','category':'category'}[params['group']]
            group_sql=f"(SELECT coalesce(json_agg(g),'[]'::json) FROM (SELECT coalesce(nullif({col},''),'未填写') value,count(*) count FROM selected GROUP BY 1) g)"
        # One materialized collection serves tabs, full group counts and the page.
        sql=collection+f""", stats AS (SELECT {counts} FROM filtered)
          SELECT stats.*, {group_sql} groups, page.rows FROM stats CROSS JOIN LATERAL (
            SELECT coalesce(json_agg(p),'[]'::json) rows FROM (
              SELECT id,order_id,line_count,prototype FROM selected ORDER BY {ordering(params)}
              LIMIT %(limit)s OFFSET (LEAST(%(offset)s / %(limit)s,GREATEST(0,(stats."{params['status']}"-1) / %(limit)s))*%(limit)s)
            ) p
          ) page"""
        combined=execute(sql,values)[0]
        total=combined[params['status']];pages=max(1,math.ceil(total/size));page=min(params['page'],pages)
        page_rows=json.loads(combined['rows']) if isinstance(combined['rows'],str) else combined['rows']
        groups=json.loads(combined['groups']) if isinstance(combined['groups'],str) else combined['groups']
        group_meta={json.dumps([params['group']+':'+g['value']],ensure_ascii=False,separators=(',',':')):{'count':g['count'],'completed':0} for g in groups}
        from uuid import UUID
        ids=[r['id'] for r in page_rows]
        facts={UUID(r['order_id']):{'line_count':r['line_count'],'prototype':r['prototype']} for r in page_rows}
        projected={r['id']:r for r in rows(ctx,params['ledgerId'],ZoneInfo(params['timeZone']),ids,facts)} if ids else {}
        return dict(ok=True,items=[projected[str(pk)] for pk in ids],page=page,pageSize=size,total=total,totalPages=pages,
                    tabs=[dict(id=key,label=label,count=combined[key]) for key,label in TABS],groupMeta=group_meta)


def filter_options(ctx, params):
    with read_scope():
        base,values=authorized(ctx,params)
        field=params['field'];joins='';order='orders o'
        # Only buyer/category need legacy prototype eligibility. No full list projection.
        if field in ('buyer','category'):
            base+=ORDER_FACTS;order='order_data o'
        expression={'id':'l.id::text','supplier':"coalesce(nullif(o.header->'supplierSnapshot'->>'name',''),s.name,'')",
                    'buyer':"coalesce(nullif(o.prototype->>'buyer',''),%(people)s::jsonb->>o.buyer_user_id,o.buyer_user_id)",
                    'category':"coalesce(nullif(o.prototype->>'category',''),'物料')",'received':"coalesce(w.received_quantity,0)::float8::text",
                    'due':"coalesce(coalesce(l.required_date,CASE WHEN lc.n=1 THEN o.required_date END)::text,'')",
                    'inspection':"''",'purpose':"CASE o.purpose WHEN 'task' THEN '任务采购' WHEN 'stock' THEN '滚动备库' WHEN 'independent' THEN '独立采购' ELSE '' END",
                    'note':'o.note','action':"''",'taskId':"coalesce(a.task_id::text,'')"}[field]
        if field=='due':
            base+=', candidate_line_counts AS (SELECT l.order_id,count(*) n FROM purchase_order_lines l JOIN orders o ON o.id=l.order_id GROUP BY l.order_id)'
            joins=' JOIN candidate_line_counts lc ON lc.order_id=o.id'
        if field=='taskId':
            base+=', candidate_allocations AS (SELECT DISTINCT ON(a.order_line_id) a.order_line_id,a.task_id FROM purchase_allocations a JOIN orders o ON o.id=a.order_id ORDER BY a.order_line_id,a.created_at,a.id)'
            joins=' LEFT JOIN candidate_allocations a ON a.order_line_id=l.id'
        if field=='supplier':
            joins=' LEFT JOIN supplier_ledger_profiles sp ON sp.id=o.supplier_profile_id LEFT JOIN suppliers s ON s.id=sp.supplier_id'
        if field=='received':
            joins=' LEFT JOIN warehouse_feedbacks w ON w.order_line_id=l.id AND w.is_current'
            expression=f"CASE WHEN coalesce(w.received_quantity,0)=0 THEN '' WHEN position('.' in ({expression}))=0 AND position('e' in ({expression}))=0 THEN ({expression})||'.0' ELSE ({expression}) END"
        if field=='buyer':
            values['people']=json.dumps({str(p.get('userId')):p.get('name') or p.get('rawName') or str(p.get('userId')) for p in ctx.employees})
        values.update(search=params['optionQuery'].strip().casefold(),offset=(params['optionPage']-1)*50)
        sql=base+f', candidates AS (SELECT DISTINCT {expression} value FROM purchase_order_lines l JOIN {order} ON o.id=l.order_id {joins}), matched AS MATERIALIZED (SELECT value FROM candidates WHERE position(%(search)s in {folded("value")})>0)'
        result=execute(sql+f''' SELECT (SELECT count(*) FROM matched) total,
            (SELECT coalesce(json_agg(p),'[]'::json) FROM
             (SELECT value FROM matched ORDER BY value COLLATE {COLLATION},value COLLATE "C" LIMIT 50 OFFSET %(offset)s) p) items''',values)[0]
        items=json.loads(result['items']) if isinstance(result['items'],str) else result['items']
        return dict(ok=True,items=[dict(value=r['value'],label=r['value'] or '未填写') for r in items],total=result['total'],page=params['optionPage'],pageSize=50)


def export_rows(ctx, params):
    with read_scope():
        base,values,actor=prepare(ctx,params)
        where=predicates(params,values,actor)
        sql=base+f' SELECT id,order_id,line_count,prototype FROM result WHERE {where} AND {STATUS[params["status"]]} ORDER BY {ordering(params)}'
        # A server-side cursor keeps ordered IDs bounded and one consistent collection.
        import uuid
        with connection.connection.cursor(name='followup_'+uuid.uuid4().hex) as cursor:
            cursor.execute(sql,values)
            while True:
                batch=cursor.fetchmany(500)
                ids=[r[0] for r in batch]
                facts={r[1]:{'line_count':r[2],'prototype':json.loads(r[3]) if isinstance(r[3],str) else r[3]} for r in batch}
                if not ids:
                    break
                projected={r['id']:r for r in rows(ctx,params['ledgerId'],ZoneInfo(params['timeZone']),ids,facts)}
                yield [projected[str(pk)] for pk in ids]
