#!/usr/bin/env python3
"""Offline reconciliation planner. Reads workbook + separately exported app snapshots."""
import argparse
import collections
import copy
import csv
import datetime
import hashlib
import json
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


def norm(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or ""))).strip()


def amount(value):
    return Decimal(str(value or 0)).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def source_row(raw, *, legacy=False, row_number=None):
    columns = {"code": "I", "product_name": "J", "model": "K", "unit": "L", "quantity": "M", "quote": "O", "total": "P", "remark": "Q", "a1": "AB", "a0": "AA", "bom": "Z"} if legacy else {"code": "J", "product_name": "K", "model": "L", "unit": "M", "quantity": "N", "quote": "S", "total": "T", "remark": "P", "a1": "W", "a0": "V", "bom": "U"}
    row = {key: raw.get(col, "") for key, col in columns.items()}
    for key in ("quote", "total", "a1", "a0", "bom"):
        row[key] = str(amount(row[key])) if row[key] not in (None, "") else None
    row["quantity"] = str(Decimal(str(row["quantity"] or 0)))
    row.update(account=norm(raw.get("A")), document=norm(raw.get("F")), name=norm(raw.get("G")), buyer=norm(raw.get("H")), owner=norm(raw.get("E")), enduser=norm(raw.get("I")) if not legacy else "", order_type=norm(raw.get("C")), row_number=row_number or raw.get("_row"), raw=raw)
    return row


def base_key(row):
    return tuple(norm(row[key]) for key in ("account", "document", "code"))


def signature(row):
    return (*base_key(row), norm(row["model"]), norm(row["unit"]), *(str(Decimal(row[key])) if row[key] is not None else None for key in ("quantity", "quote", "total", "a1", "a0", "bom")))


def build(workbook, crm, mall):
    from openpyxl import load_workbook
    source_hash = hashlib.sha256(workbook.read_bytes()).hexdigest()
    book = load_workbook(workbook, read_only=True, data_only=True)
    raw_rows = []
    for index, values in enumerate(book['Sheet1'].iter_rows(values_only=True), 1):
        if index == 1:
            if values[5] != '订单编号' or values[6] != '商机名称':
                raise ValueError('工作簿表头不符')
            continue
        raw = {}
        for col, value in zip('ABCDEFGHIJKLMNOPQRSTUVW', values[:23]):
            raw[col] = value.isoformat()[:10] if isinstance(value, (datetime.date, datetime.datetime)) else value
        raw_rows.append(source_row(raw, row_number=index))
    book.close()
    active = {o['opportunity_id']: o for o in crm['opportunities'] if not o['deleted_at']}
    by_name = collections.defaultdict(set); by_document = collections.defaultdict(set)
    for oid, o in active.items():
        by_name[norm(o['name'])].add(oid)
        if o['contract_no']: by_document[norm(o['contract_no'])].add(oid)
    orders = collections.defaultdict(list)
    for row in raw_rows: orders[(row['account'], row['document'])].append(row)
    grouped = collections.defaultdict(list); issues = []; pending_ids = collections.defaultdict(list); proposed = {}; new_customers = {}
    customers = {c['customer_id']: c for c in crm['customers'] if not c['deleted_at']}
    customer_names = collections.defaultdict(set)
    for cid, c in customers.items():
        for field in ('name','full_name','short_name'):
            if c[field]: customer_names[norm(c[field])].add(cid)
    employees = collections.defaultdict(list)
    for e in crm['employees']: employees[norm(e['name'])].append(e)
    for (account, document), rows in orders.items():
        names = {r['name'] for r in rows}; nc = set().union(*(by_name[n] for n in names)); dc = by_document[document]
        candidates = nc & dc if nc and dc else nc | dc
        if document.isdigit() or re.fullmatch(r"\d{4}-\d{2}-\d{2}", document):
            issues.append({'order': document, 'rows': [r['row_number'] for r in rows], 'reason':'串列，须核对原单'})
            for cid in nc | dc:pending_ids[cid].append('订单串列，不能部分覆盖总额')
            continue
        if len(candidates) != 1 and (nc or dc):
            reason = '名称与订单号冲突' if nc and dc and not candidates else '商机对应不唯一'
            issues.append({'order':document,'rows':[r['row_number'] for r in rows],'reason':reason,'candidates':sorted(nc|dc)})
            for cid in nc|dc:pending_ids[cid].append(reason)
            continue
        if len(candidates)==1:
            cid=next(iter(candidates))
            if active[cid]['stage']!='已签合同':
                issues.append({'order':document,'reason':'现有商机不是已签合同','rows':[r['row_number'] for r in rows]});continue
            grouped[cid].extend(rows);continue
        buyers={r['buyer'] for r in rows};owners={r['owner'] for r in rows}
        if len(names)!=1 or len(buyers)!=1 or len(owners)!=1:
            issues.append({'order':document,'reason':'新商机名称/客户/业务员不唯一','rows':[r['row_number'] for r in rows]});continue
        name=next(iter(names));buyer=next(iter(buyers));owner_name=next(iter(owners));owner_matches=employees[owner_name]
        if len(owner_matches)!=1:
            issues.append({'order':document,'reason':'业务员身份不唯一或未找到','rows':[r['row_number'] for r in rows]});continue
        customer_ids=customer_names[buyer]
        if len(customer_ids)>1:
            issues.append({'order':document,'reason':'购货客户对应不唯一','rows':[r['row_number'] for r in rows]});continue
        if any(norm(o['name'])==name and o['deleted_at'] for o in crm['opportunities']):
            issues.append({'order':document,'reason':'存在同名已删除商机，须确认是否恢复','rows':[r['row_number'] for r in rows]});continue
        owner=owner_matches[0]
        if customer_ids:
            customer=customers[next(iter(customer_ids))]
        else:
            customer={'customer_id':'customer-ledger-'+digest(buyer)[:24],'name':buyer,'owner':owner_name,'owner_user_id':owner['user_id'],'created_by':'signed-order-sync'}
            new_customers[customer['customer_id']]=customer
        cid='opp-ledger-'+digest([account,name,buyer])[:24]
        proposed[cid]={'opportunity_id':cid,'name':name,'customer_id':customer['customer_id'],'customer_name':customer['name'],'owner':owner_name,'owner_user_id':owner['user_id'],'stage':'已签合同','source':workbook.name,'contract_no':document,'order_type':'项目销售' if any('集成' in r['order_type'] for r in rows) else '产品销售','updated_at':None}
        grouped[cid].extend(rows)
    mall_opps={o['id']:o for o in mall['opportunities']};by_crm=collections.defaultdict(list);items=collections.defaultdict(list)
    for i in mall['items']:items[i['solution_id']].append(i)
    for s in mall['solutions']:
        o=mall_opps[s['opportunity_id']]
        if s['is_current'] and not s['is_deleted'] and s['review_status']=='approved' and not o['is_deleted']:by_crm[o['linked_crm_opportunity_id'] or o['source_opportunity_id']].append(s)
    states={s['solution_id']:s for s in mall['solution_states']}
    products=collections.defaultdict(list)
    for p in mall['products']:
        if not p['is_deleted']:products[norm(p['kingdee_code'])].append(p)
    crm_plan=[];mall_plan=[];report=[]
    def new_item(row):
        if row['a1'] is None or Decimal(row['quantity'])<=0:raise ValueError('数量或 A1 不完整')
        if amount(Decimal(row['quantity'])*Decimal(row['quote']))!=amount(row['total']):raise ValueError('新增/改价明细单价乘数量与价税合计不一致')
        candidates=products[norm(row['code'])]
        if len(candidates)>1:raise ValueError('商品编码对应多个商城商品')
        p=candidates[0] if candidates else None
        if not p and row['raw'].get('R')=='自制产品':raise ValueError('自制产品缺少唯一商品及品牌对应')
        snap={'name':str(row['product_name']),'model':str(row['model'] or ''),'unit':str(row['unit'] or ''),'kingdee_code':str(row['code']),'brand':p['brand'] if p else '', 'import_source':'excel','import_match_status':'matched' if p else 'temporary','import_unmatched':False,'signed_order_reconciliation':{'source_file':workbook.name,'source_sha256':source_hash,'source_row':row['row_number'],'raw_cells':row['raw']}}
        return {'product_id':p['id'] if p else None,'snapshot_json':snap,'quantity':row['quantity'],'actual_factory_unit_price':row['quote'],'bid_unit_price':row['quote'],'a1_unit_price':row['a1'],'cost_price':row['a1'],'a0_unit_price':row['a0'],'bom_unit_price':row['bom'],'remark':str(row['remark'] or '')}
    for cid,rows in grouped.items():
        o=active.get(cid) or proposed[cid];ss=by_crm[cid];reasons=list(pending_ids[cid]);patches={};additions=[];base=None
        total=str(amount(sum(Decimal(r['total'] or 0) for r in rows)))
        docs=sorted({r['document'] for r in rows});row_ids=[r['row_number'] for r in rows]
        try:
            if reasons:raise ValueError('该商机涉及其他冲突订单，不能部分覆盖总额')
            if len(ss)>1:raise ValueError('有多个当前方案，须先排除重复覆盖')
            if ss:
                base=ss[0];origin={};untracked=[]
                for item in items[base['id']]:
                    snap=item['snapshot_json'] or {}
                    marker=snap.get('signed_order_reconciliation') or {}
                    legacy=False
                    if not marker.get('raw_cells') or marker.get('source_file')!=workbook.name:
                        marker=snap.get('operation_statistics_import') or {};legacy=True
                        if not marker.get('raw_cells') or marker.get('source_file')!='新导入.xlsx':untracked.append(item);continue
                    raw=marker['raw_cells']
                    number=raw.get('_row',snap.get('source_row')) if legacy else marker.get('source_row')
                    if number is None:raise ValueError('原方案缺少来源行号')
                    key=(legacy,number)
                    entry=origin.setdefault(key,{'source':source_row(raw,legacy=legacy,row_number=number),'parts':[]});entry['parts'].append(item)
                if untracked:raise ValueError('现有方案含人工维护或非同源明细，需核实后更新')
                remaining=list(rows);pairs=[];unmatched=[]
                for entry in origin.values():
                    found=next((i for i,r in enumerate(remaining) if signature(r)==signature(entry['source'])),None)
                    if found is None:unmatched.append(entry)
                    else:pairs.append((entry,remaining.pop(found)))
                for entry in unmatched:
                    matches=[i for i,r in enumerate(remaining) if base_key(r)==base_key(entry['source'])]
                    if len(matches)!=1:raise ValueError('原明细减少或存在多个变更候选，需核对')
                    pairs.append((entry,remaining.pop(matches[0])))
                for entry,row in pairs:
                    old=entry['source'];parts=entry['parts']
                    if sum(Decimal(i['quantity']) for i in parts)!=Decimal(old['quantity']):raise ValueError('当前方案数量已人工修改，需核对')
                    price_changed=any(Decimal(old[k] or 0)!=Decimal(row[k] or 0) for k in ('quantity','quote','total'))
                    current_total=amount(sum(Decimal(i['quantity'])*Decimal(i['actual_factory_unit_price'] or 0) for i in parts))
                    if not price_changed and current_total!=amount(row['total']):raise ValueError('当前报价已人工调整，需核对')
                    if price_changed and (len(parts)!=1 or amount(Decimal(row['quote'])*Decimal(row['quantity']))!=amount(row['total'])):raise ValueError('改价涉及金额分摊或尾差，需核对')
                    for item in parts:
                        patch={}
                        for src,field in [('a1','a1_unit_price'),('a0','a0_unit_price'),('bom','bom_unit_price')]:
                            current=item[field]
                            if old[src]==row[src] and current is not None:
                                if amount(current) != amount(row[src]):
                                    raise ValueError('当前方案成本已人工修改且与新底账不同')
                                continue
                            if current is not None and amount(current)!=amount(old[src]) and amount(current)!=amount(row[src]):raise ValueError('当前方案成本已人工修改且与新底账不同')
                            if current!=row[src]:
                                patch[field]=row[src]
                                if src=='a1':patch['cost_price']=row[src]
                        if price_changed:
                            if amount(item['actual_factory_unit_price'])!=amount(old['quote']):raise ValueError('当前报价已人工调整，需核对')
                            patch.update(quantity=row['quantity'],actual_factory_unit_price=row['quote'],bid_unit_price=row['quote'])
                        if patch:
                            snap=copy.deepcopy(item['snapshot_json']);snap['signed_order_reconciliation']={'source_file':workbook.name,'source_sha256':source_hash,'source_row':row['row_number'],'raw_cells':row['raw']};patch['snapshot_json']=snap;patches[str(item['id'])]=patch
                additions=[new_item(row) for row in remaining]
            else:additions=[new_item(row) for row in rows]
        except ValueError as exc:reasons.append(str(exc));patches={};additions=[]
        operation_key=digest([source_hash,cid,'mall',patches,additions])
        if not reasons and (patches or additions):
            mp={'operation_key':operation_key,'crm_id':cid,'name':o['name'][:200],'source_rows':row_ids,'source_tax_total':total,'documents':docs,'item_patches':patches,'new_items':additions}
            if base:mp.update(base_solution_id=base['id'],expected_content_revision=states[base['id']]['content_revision'])
            else:mp['opportunity']={'name':o['name'][:200],'customer_id':o['customer_id'],'customer_name':o['customer_name'][:200],'owner_user_id':o['owner_user_id'],'owner_name':o['owner'],'order_type':o['order_type'],'contract_no':o['contract_no']}
            mall_plan.append(mp)
        creating=cid in proposed
        if creating and reasons:
            issues.append({'order':'；'.join(docs),'rows':row_ids,'reason':'；'.join(reasons)});continue
        patch={}
        if creating:
            dates=sorted({str(r['raw'].get('B')) for r in rows if r['raw'].get('B')})
            if not dates:raise ValueError('新商机缺少日期')
            patch={k:o[k] for k in ['name','customer_id','customer_name','owner','owner_user_id','stage','source','contract_no','order_type']}
            patch.update(signing_customer_id=o['customer_id'],signing_customer_name=o['customer_name'],status='进行中',probability=100,amount=total,our_amount=total,total_amount=total,project_time=dates[0][:7],order_time=dates[0],created_by='signed-order-sync',overview='历史订单导入；具体原始订单、人员及来源行见订单核对记录。',contract_info='历史订单数据同步；不代表新增合同审批记录。')
        elif not reasons and amount(o['our_amount'])!=amount(total):
            # Commercial project totals can exceed our actual order amount.
            patch['our_amount']=total
            if o['source']=='新导入.xlsx' and amount(o['total_amount'])==amount(o['our_amount']) and amount(o['amount'])==amount(o['our_amount']):patch.update(amount=total,total_amount=total)
            elif amount(total)>amount(o['total_amount']):
                reasons.append('底账我方金额超过现有项目总金额，须核实项目金额');patch={}
                mall_plan=[x for x in mall_plan if x['crm_id']!=cid]
        reconciliation={'state':'pending' if reasons else 'synchronized' if (patch or patches or additions) else 'checked','reasons':sorted(set(reasons)),'documents':docs,'source_rows':row_ids,'source_tax_total':total,'source_owners':sorted({r['owner'] for r in rows}),'buyers':sorted({r['buyer'] for r in rows}),'end_users':sorted({r['enduser'] for r in rows}),'mall_solution_ids_before':[s['id'] for s in ss],'mall_operation_key':operation_key if any(x['crm_id']==cid for x in mall_plan) else None}
        cp={'id':cid,'create':creating,'expected_updated_at':o['updated_at'],'patch':patch,'reconciliation':reconciliation};cp['operation_key']=digest([source_hash,cid,'crm',patch,reconciliation])
        if creating and o['customer_id'] in new_customers:cp['new_customer']=new_customers[o['customer_id']]
        crm_plan.append(cp);report.append({'crm_id':cid,'name':o['name'],'create':creating,'state':reconciliation['state'],'rows':len(rows),'amount':total,'solution_ids':reconciliation['mall_solution_ids_before'],'reason':'；'.join(reconciliation['reasons'])})
    for cid,o in active.items():
        if o['stage']!='已签合同' or cid in grouped:continue
        reason='；'.join(pending_ids[cid]) or '完整底账未匹配到此商机；保留原记录待核实'
        recon={'state':'pending','reasons':[reason],'source_rows':[],'documents':[],'mall_solution_ids_before':[s['id'] for s in by_crm[cid]]}
        cp={'id':cid,'expected_updated_at':o['updated_at'],'patch':{},'reconciliation':recon,'operation_key':digest([source_hash,cid,'crm',recon])};crm_plan.append(cp)
        report.append({'crm_id':cid,'name':o['name'],'create':False,'state':'pending','rows':0,'amount':o['our_amount'],'solution_ids':recon['mall_solution_ids_before'],'reason':reason})
    common={'source_file':workbook.name,'source_sha256':source_hash}
    return {**common,'operations':crm_plan},{**common,'operations':mall_plan},report,issues


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--workbook',type=Path,required=True);parser.add_argument('--crm-snapshot',type=Path,required=True);parser.add_argument('--mall-snapshot',type=Path,required=True);parser.add_argument('--output-dir',type=Path,required=True);args=parser.parse_args()
    crm_plan,mall_plan,report,issues=build(args.workbook,json.loads(args.crm_snapshot.read_text()),json.loads(args.mall_snapshot.read_text()))
    args.output_dir.mkdir(parents=True,exist_ok=True)
    for name,data in [('crm-plan.json',crm_plan),('mall-plan.json',mall_plan),('reconciliation.json',report),('unresolved-orders.json',issues)]:
        path=args.output_dir/name;path.write_text(json.dumps(data,ensure_ascii=False,indent=2));path.chmod(0o600)
    with (args.output_dir/'逐商机对账.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=['crm_id','name','create','state','rows','amount','solution_ids','reason']);writer.writeheader();writer.writerows(report)
    print(json.dumps({'crm_operations':len(crm_plan['operations']),'mall_operations':len(mall_plan['operations']),'states':dict(collections.Counter(r['state'] for r in report)),'new_crm':sum(r['create'] for r in report),'unresolved_orders':len(issues),'versions':sum(bool(o.get('base_solution_id')) for o in mall_plan['operations'])},ensure_ascii=False))

if __name__=='__main__':main()
