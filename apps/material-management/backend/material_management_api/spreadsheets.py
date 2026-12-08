from io import BytesIO
from urllib.parse import quote
from zipfile import ZipFile, BadZipFile
from xml.etree.ElementTree import ParseError
from openpyxl.utils.exceptions import InvalidFileException

from django.core import signing
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from openpyxl import Workbook, load_workbook

from .catalog import (endpoint, CatalogError, TEXT_FIELDS, NUMBER_FIELDS, body, material_query, material_data,
                      material_values, touch, audit, bom_data)
from .models import Material, Bom, CatalogSettings

COLUMNS = [('materialCode','物料代码'),('materialName','物料名称'),('drawingNumber','图号'),('materialSpec','物料规格'),
           ('unit','单位'),('materialCategory','物料分类'),('supplyType','来源类型'),('workshopProcess','车间工艺'),
           *[(k,v[2]) for k,v in TEXT_FIELDS.items() if k not in {'materialCode','materialName','drawingNumber','materialSpec','unit','materialCategory','supplyType'}],
           *[(k,v[1]) for k,v in NUMBER_FIELDS.items()]]
SALT='material-management-material-import-v1'


def excel_response(headers, rows, filename):
    book=Workbook(write_only=True);sheet=book.create_sheet('资料')
    def cell(value):
        if isinstance(value,list):value='、'.join(str(v) for v in value)
        if value is None:return ''
        value=str(value)
        return "'"+value if value.startswith(('=','+','-','@','\t','\r')) else value
    sheet.append(headers)
    for row in rows:sheet.append([cell(v) for v in row])
    output=BytesIO();book.save(output)
    response=HttpResponse(output.getvalue(),content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition']="attachment; filename*=UTF-8''"+quote(filename)
    return response


@endpoint()
def material_export(request):
    rows=[] if request.GET.get('template')=='1' else material_query(request).iterator(chunk_size=1000)
    return excel_response([label for _,label in COLUMNS],([data.get(key,'') for key,_ in COLUMNS] for data in map(material_data, rows)),
                          '物料导入模板.xlsx' if request.GET.get('template')=='1' else '物料档案.xlsx')


@endpoint()
def bom_export(request,record_id):
    data=bom_data(Bom.objects.get(pk=record_id),structure=True)
    return excel_response(['节点编号','上级节点','物料代码','物料名称','单层用量','累计用量','单位','节点备注'],
        ([r['id'],r['parentId'],r['materialCode'],r['materialName'],r['quantity'],r['extendedQuantity'],r['unit'],r['remark']] for r in data['nodes']),
        data['code']+'.xlsx')


@endpoint(('POST',))
def import_preview(request):
    upload=request.FILES.get('file')
    if not upload or upload.size>5*1024*1024 or not upload.name.lower().endswith('.xlsx'):
        raise CatalogError('请选择不超过 5 MB 的 .xlsx 文件')
    raw=upload.read()
    try:
        with ZipFile(BytesIO(raw)) as archive:
            if sum(entry.file_size for entry in archive.infolist())>40*1024*1024:raise CatalogError('解压后的表格过大')
        book=load_workbook(BytesIO(raw),read_only=True,data_only=False)
    except (BadZipFile,ValueError,KeyError,ParseError,InvalidFileException):raise CatalogError('无法读取 Excel 文件，请使用导入模板') from None
    try:
        if not book.worksheets:raise CatalogError('表格没有工作表')
        sheet=book.worksheets[0]
        if sheet.max_row and sheet.max_row>1001:raise CatalogError('每次最多导入 1000 行，请拆分文件')
        if sheet.max_column and sheet.max_column>len(COLUMNS):raise CatalogError('列数超出模板范围，请使用本系统模板')
        iterator=sheet.iter_rows(max_row=1002,max_col=len(COLUMNS)+1,values_only=True)
        headers=next(iterator,None)
        if not headers:raise CatalogError('表格没有表头')
        mapping={label:key for key,label in COLUMNS};mapping.update({key:key for key,_ in COLUMNS})
        selected=[];seen_headers=set()
        for value in headers:
            if value is None:selected.append(None);continue
            key=mapping.get(str(value).strip())
            if not key or key in seen_headers:raise CatalogError('表头未知或重复，请使用本系统导入模板')
            seen_headers.add(key);selected.append(key)
        if not {'materialCode','materialName','unit'}<=seen_headers:raise CatalogError('表头须包含物料代码、物料名称、单位')
        rows=[];errors=[];codes=set()
        for number,raw_row in enumerate(iterator,2):
            if not any(v is not None and str(v).strip() for v in raw_row):continue
            if number>1001:raise CatalogError('每次最多导入 1000 行，请拆分文件')
            if any(isinstance(v,str) and v.startswith('=') for v in raw_row):raise CatalogError(f'第 {number} 行包含公式，请粘贴为数值后导入')
            row={key:str(value).strip() if value is not None else '' for key,value in zip(selected,raw_row) if key}
            if 'workshopProcess' in row:row['workshopProcess']=[v.strip() for v in row['workshopProcess'].replace(',','、').replace('，','、').split('、') if v.strip()]
            if not row.get('materialStatus'):row['materialStatus']='启用'
            try:
                material_values(row)
                if row['materialCode'] in codes:raise CatalogError('文件内物料代码重复')
                codes.add(row['materialCode']);rows.append({'rowNumber':number,'data':row})
            except CatalogError as exc:errors.append({'row':number,'error':exc.message})
        existing=set(Material.objects.filter(material_code__in=codes).values_list('material_code',flat=True))
        for row in rows:
            if row['data']['materialCode'] in existing:errors.append({'row':row['rowNumber'],'error':'物料代码已存在，本次导入只新增，不覆盖现有物料'})
        if not rows and not errors:raise CatalogError('没有可导入的物料')
        token='' if errors else signing.dumps({'user':request.auth_user_id,'rows':rows},salt=SALT,compress=True)
        return JsonResponse({'ok':True,'total':len(rows)+len([e for e in errors if not any(r['rowNumber']==e['row'] for r in rows)]),
                             'rows':[{'rowNumber':r['rowNumber'],**r['data']} for r in rows],'errors':errors,'token':token})
    finally:book.close()


@endpoint(('POST',))
def import_apply(request):
    token=body(request).get('token','')
    if not isinstance(token,str) or len(token)>4*1024*1024:raise CatalogError('导入凭证无效，请重新预览')
    try:payload=signing.loads(token,salt=SALT,max_age=1800)
    except signing.BadSignature:raise CatalogError('导入预览已过期或无效，请重新预览',409) from None
    if payload.get('user')!=request.auth_user_id:raise CatalogError('导入预览属于其他账号',403)
    with transaction.atomic():
        CatalogSettings.objects.select_for_update().get(pk=1)
        created=[]
        for row in payload['rows']:
            item=Material(**material_values(row['data']));touch(item,request,created=True)
            audit(request,'material',item,'Excel 导入',after=material_data(item));created.append(str(item.pk))
    return JsonResponse({'ok':True,'created':len(created)},status=201)
