"""One-time neutral snapshot import. This command has no source database/API client."""
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from material_management_api.catalog import DEFAULT_DICTIONARIES, MAX_DEPTH, MAX_NODES, decimal_value
from material_management_api.models import (Material, Bom, BomNode, CatalogSettings, CatalogHistory, InitialCatalogImport)


def parsed_fields(model, row, excluded):
    values={}
    for field in model._meta.concrete_fields:
        if field.name in excluded or field.name not in row:continue
        value=row[field.name]
        if value is None and not field.null and field.get_internal_type() in {'CharField','TextField'}:value=''
        try:values[field.name]=field.clean(value,None)
        except Exception as exc:raise CommandError(f'快照字段不合法：{model.__name__}.{field.name}: {exc}') from None
    return values


def prepare_snapshot(payload):
    if payload.get('schema')!='material-management-snapshot-v1':raise CommandError('快照格式不匹配')
    if not all(isinstance(payload.get(key),list) for key in ('materials','boms','nodes')):raise CommandError('快照集合不完整')
    materials={};codes=set();dates={};boms={};bom_codes=set();nodes={};node_dates={};children=defaultdict(list);counts=defaultdict(int)
    for row in payload['materials']:
        key=str(row['id'])
        if key in materials or not row.get('material_code') or row['material_code'] in codes:raise CommandError('快照物料编号或编码重复/为空')
        values=parsed_fields(Material,row,{'id','revision'})
        if values.get('material_status')=='废弃':values['material_status']='停用'
        item=Material(**values);materials[key]=item;codes.add(item.material_code)
        dates[item.pk]=(values.get('created_at'),values.get('updated_at'))
    for row in payload['boms']:
        key=str(row['id'])
        if key in boms:raise CommandError('快照 BOM 编号重复')
        values=parsed_fields(Bom,row,{'id','revision','code','name','model'})
        code=str(row.get('code') or '').strip()
        if not code or code in bom_codes:code='BOM-'+uuid4().hex[:12].upper()
        if len(code)>128:raise CommandError('BOM 编码过长')
        item=Bom(**values,code=code,name=str(row.get('name') or code),model=str(row.get('model') or ''))
        if len(item.name)>255 or len(item.model)>255:raise CommandError('BOM 名称或型号过长')
        if row.get('product_deleted'):item.deleted_at=timezone.datetime.fromisoformat(row['product_deleted'])
        boms[key]=item;bom_codes.add(code);dates[item.pk]=(values.get('created_at'),values.get('updated_at'))
    for row in payload['nodes']:
        key=str(row['id']);bom_key=str(row['bom_id']);material_key=str(row['material_id']);parent_key=str(row['parent_id']) if row['parent_id'] else ''
        if key in nodes or bom_key not in boms or material_key not in materials:raise CommandError('快照节点引用不存在或重复')
        counts[bom_key]+=1
        if counts[bom_key]>MAX_NODES:raise CommandError('单个 BOM 节点过多')
        attributes={k:v for k,v in row.items() if k not in {'id','bom_id','parent_id','material_id','quantity','node_type','sort_order','remark','created_at','updated_at'}}
        item=BomNode(bom=boms[bom_key],material=materials[material_key],quantity=decimal_value(row['quantity'],'节点数量',positive=True,digits=14),
                     node_type=row.get('node_type','part'),sort_order=row.get('sort_order',0),remark=row.get('remark',''),attributes=attributes)
        nodes[key]=(item,parent_key,bom_key);children[(bom_key,parent_key)].append(key)
    ordered=[];seen=set()
    for bom_key in boms:
        stack=[(key,0) for key in children[(bom_key,'')]]
        while stack:
            key,depth=stack.pop()
            if key in seen or depth>=MAX_DEPTH:raise CommandError('快照 BOM 存在循环或层级过深')
            seen.add(key);item,parent_key,_=nodes[key]
            if parent_key:item.parent=nodes[parent_key][0]
            ordered.append(item);stack.extend((child,depth+1) for child in children[(bom_key,key)])
    if len(seen)!=len(nodes):raise CommandError('快照包含循环、跨 BOM 上级或孤立节点')
    return list(materials.values()),list(boms.values()),ordered,dates


class Command(BaseCommand):
    help='校验或一次性导入独立物料/BOM 快照；默认只检查，--apply 才写入本 App 数据库'

    def add_arguments(self, parser):
        parser.add_argument('snapshot');parser.add_argument('--sha256',required=True);parser.add_argument('--apply',action='store_true')

    def handle(self,*args,**options):
        raw=Path(options['snapshot']).read_bytes();digest=hashlib.sha256(raw).hexdigest()
        if digest!=options['sha256']:raise CommandError('快照 SHA-256 不匹配')
        try:payload=json.loads(raw)
        except ValueError:raise CommandError('快照 JSON 损坏') from None
        materials,boms,nodes,dates=prepare_snapshot(payload)
        counts={'materials':len(materials),'boms':len(boms),'nodes':len(nodes),'recycledMaterials':sum(bool(x.deleted_at) for x in materials)}
        if not options['apply']:
            self.stdout.write(json.dumps({'validated':True,'sha256':digest,**counts}));return
        with transaction.atomic():
            settings=CatalogSettings.objects.select_for_update().get(pk=1)
            if InitialCatalogImport.objects.exists() or Material.objects.exists() or Bom.objects.exists():raise CommandError('只允许向空库执行一次初始复制，禁止重复导入或覆盖现有资料')
            Material.objects.bulk_create(materials,batch_size=500);Bom.objects.bulk_create(boms,batch_size=500)
            for rows,model in [(materials,Material),(boms,Bom)]:
                for item in rows:
                    created,updated=dates[item.pk]
                    if created:item.created_at=created
                    if updated:item.updated_at=updated
                model.objects.bulk_update(rows,['created_at','updated_at'],batch_size=500)
            # Parents precede children; PostgreSQL checks deferred FK constraints at commit.
            BomNode.objects.bulk_create(nodes,batch_size=500)
            options_dict={key:list(values) for key,values in DEFAULT_DICTIONARIES.items()}
            for item in materials:
                for key,values in [('materialCategory',[item.material_category]),('supplyType',[item.supply_type]),('workshopProcess',item.workshop_process)]:
                    for value in values:
                        if value and value not in options_dict[key]:options_dict[key].append(value)
            settings.dictionaries=options_dict;settings.revision+=1;settings.save()
            InitialCatalogImport.objects.create(pk=1,digest=digest,counts=counts)
            CatalogHistory.objects.create(kind='initialImport',record_id='1',action='一次性初始化复制',actor_id='deployment',
                after={'sha256':digest,'exportedAt':payload.get('exportedAt'),**counts})
            actual={'materials':Material.objects.count(),'boms':Bom.objects.count(),'nodes':BomNode.objects.count(),
                    'recycledMaterials':Material.objects.filter(deleted_at__isnull=False).count()}
            if actual!=counts:raise CommandError('导入数量不一致，事务已回滚')
        self.stdout.write(json.dumps({'imported':True,'sha256':digest,**counts}))
