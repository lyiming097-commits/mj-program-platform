"""commerce-procurement-v1 wire contract. Independently packaged by each App.

Only strings, booleans, null, arrays, objects and safe integers occur in V1.
Canonical JSON implements RFC8785 for that deliberately restricted number domain.
Never coerce a JSON float to a demand quantity.
"""
import hashlib
import json
import re
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

VERSION = 'commerce-procurement-v1'
MAX_VERSION = 9223372036854775807
FEATURES = dict.fromkeys(('immutableOrderReleases', 'stableExecutionLineIds', 'incrementalChanges',
                         'sourceWithdrawal', 'releaseAttachments', 'intakeReturnEvents', 'intakeReturnResubmission'), True)


class BridgeError(Exception):
    def __init__(self, message, code='INVALID_PAYLOAD', status=400, *, field=None, line=None, retryable=False):
        super().__init__(message)
        self.code, self.status = code, status
        self.detail = {'retryable': retryable, 'field': field, 'sourceLineId': line}


def require(ok, message, code='INVALID_PAYLOAD', status=400, **detail):
    if not ok:
        raise BridgeError(message, code, status, **detail)


def canonical(value):
    def encode(v):
        if v is None: return 'null'
        if v is True: return 'true'
        if v is False: return 'false'
        if isinstance(v, int):
            require(abs(v) <= 9007199254740991, 'JSON 整数超出安全范围')
            return str(v)
        if isinstance(v, str):
            try: v.encode('utf-8')
            except UnicodeError: raise BridgeError('文本包含无效 Unicode')
            return json.dumps(v, ensure_ascii=False, separators=(',', ':'))
        if isinstance(v, list): return '[' + ','.join(encode(x) for x in v) + ']'
        if isinstance(v, dict):
            require(all(isinstance(k, str) for k in v), 'JSON 字段名须为文本')
            try: keys = sorted(v, key=lambda k: k.encode('utf-16-be'))
            except UnicodeError: raise BridgeError('字段名包含无效 Unicode')
            return '{' + ','.join(encode(k) + ':' + encode(v[k]) for k in keys) + '}'
        raise BridgeError('V1 不允许浮点数或隐式类型转换')
    return encode(value).encode('utf-8')


def digest(value):
    return 'sha256:' + hashlib.sha256(canonical(value)).hexdigest()


def signature(release):
    return digest({k: v for k, v in release.items() if k != 'contentSignature'})


def obj(value, required, optional=()):
    require(isinstance(value, dict), '请求字段须为对象')
    require(set(required) <= value.keys(), '缺少字段：' + ', '.join(sorted(set(required) - value.keys())))
    require(value.keys() <= set(required) | set(optional), '包含未声明字段：' + ', '.join(sorted(value.keys() - set(required) - set(optional))))
    return value


def text(value, field, maximum, *, empty=False):
    require(isinstance(value, str) and len(value) <= maximum and (empty or bool(value.strip())),
            f'{field} 须为{maximum}字以内的文本', field=field)
    return value


def ident(value, field):
    try: UUID(value)
    except (ValueError, TypeError, AttributeError): raise BridgeError(f'{field} 须为 UUID', field=field)
    return value


def version(value, field='sourceRevision', *, zero=False):
    require(isinstance(value, str) and re.fullmatch(r'0|[1-9][0-9]*', value) and
            (0 if zero else 1) <= int(value) <= MAX_VERSION, f'{field} 须为正整数字符串', field=field)
    return int(value)


def quantity(value, field='quantity', *, nullable=False):
    if value is None and nullable: return None
    require(isinstance(value, str) and bool(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value)),
            f'{field} 须为普通十进制字符串', field=field)
    number = Decimal(value)
    require(0 < number < Decimal('10000000000000000'), f'{field} 超出数量范围', field=field)
    require(number == number.quantize(Decimal('.000001')), f'{field} 最多六位小数', 'PRECISION_EXCEEDED', field=field)
    return format(number, '.6f')


def business_date(value, field):
    require(isinstance(value, str) and bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', value)), f'{field} 须为明确日期', field=field)
    try: date.fromisoformat(value)
    except ValueError: raise BridgeError(f'{field} 日期无效', field=field)
    return value


def timestamp(value, field):
    try: valid = isinstance(value, str) and datetime.fromisoformat(value.replace('Z', '+00:00')).utcoffset() is not None
    except ValueError: valid = False
    require(valid, f'{field} 须为含时区时间', field=field)


def operator(value, *, named=False):
    obj(value, ['userId', 'actorUserId', 'isProxy'] + (['name'] if named else []))
    for key in ('userId', 'actorUserId'): text(value[key], key, 64)
    require(isinstance(value['isProxy'], bool), 'isProxy 须为布尔值')
    if named: text(value['name'], 'name', 255, empty=True)


HEADER_TEXT = {'companySubjectId':128, 'companyName':255, 'title':255, 'customerId':128,
    'customerName':255, 'projectName':255, 'contractNumber':100, 'requesterUserId':64,
    'salesUserId':64, 'businessUserId':64, 'packagingMethod':255, 'orderType':100,
    'warrantyPeriod':100, 'deliveryTerms':10000, 'note':10000}
HEADER_EMPTY = {'contractNumber', 'packagingMethod', 'orderType', 'warrantyPeriod', 'deliveryTerms', 'note'}
LINE_TEXT = {'sourceLineId':128, 'sourceContractLineId':128, 'productArchiveRevision':64, 'itemCode':128,
    'itemName':255, 'model':500, 'brand':100, 'unit':32, 'customizationContent':10000,
    'materialAttribute':100, 'salesType':100, 'shippingMethod':100, 'labelContent':5000, 'note':2000}
LINE_EMPTY = {'itemCode', 'model', 'brand', 'customizationContent', 'materialAttribute', 'salesType', 'shippingMethod', 'labelContent', 'note'}


def validate_payload(payload):
    obj(payload, [*HEADER_TEXT, 'documentDate', 'requestedDueDate', 'lines', 'attachments'])
    for key, maximum in HEADER_TEXT.items(): text(payload[key], key, maximum, empty=key in HEADER_EMPTY)
    for key in ('documentDate', 'requestedDueDate'): business_date(payload[key], key)
    lines = payload['lines']
    require(isinstance(lines, list) and 1 <= len(lines) <= 500, '采购执行明细须为1–500条', 'PAYLOAD_TOO_LARGE' if isinstance(lines,list) and len(lines)>500 else 'INVALID_PAYLOAD')
    ids, numbers = set(), set()
    for row in lines:
        obj(row, [*LINE_TEXT, 'lineNo', 'productArchiveId', 'quantity', 'perUnitQuantity', 'requestedDueDate', 'isCustom', 'productMatch'])
        for key, maximum in LINE_TEXT.items(): text(row[key], key, maximum, empty=key in LINE_EMPTY)
        require(type(row['lineNo']) is int and 1 <= row['lineNo'] <= 500 and row['lineNo'] not in numbers, '执行行序号无效或重复')
        require(row['sourceLineId'] not in ids, '执行行身份重复')
        ids.add(row['sourceLineId']); numbers.add(row['lineNo'])
        version(row['productArchiveId'], 'productArchiveId')
        quantity(row['quantity']); quantity(row['perUnitQuantity'], 'perUnitQuantity', nullable=True)
        business_date(row['requestedDueDate'], 'requestedDueDate')
        require(type(row['isCustom']) is bool, '每个执行行须明确是否定制')
        match = obj(row['productMatch'], ['original','final','sourceProductRevision','explicitSelection','differencesConfirmed',
            'quantityConfirmed','obsoleteConfirmed','confirmedByUserId','actorUserId','isProxy','confirmedAt'])
        for flag in ('explicitSelection','differencesConfirmed','quantityConfirmed','obsoleteConfirmed','isProxy'):
            require(type(match[flag]) is bool, f'{flag} 须为布尔值')
        for key in ('confirmedByUserId','actorUserId'): text(match[key],key,64)
        timestamp(match['confirmedAt'], 'confirmedAt')
        require(match['sourceProductRevision'] == row['productArchiveRevision'], '匹配确认的产品版本不一致', 'PRODUCT_CHANGED',409)
        for name in ('original','final'):
            obj(match[name], ['itemCode','itemName','unit','quantity'])
            for key, maximum in (('itemCode',128),('itemName',255),('unit',32)): text(match[name][key],key,maximum,empty=True)
            quantity(match[name]['quantity'])
        require(all(match['final'][k] == row[k] for k in ('itemCode','itemName','unit')) and
                Decimal(match['final']['quantity']) == Decimal(row['quantity']), '产品匹配确认已失效','PRODUCT_CHANGED',409)
        differences = [k for k in ('itemCode','itemName','unit') if match['original'][k].strip() and match['original'][k].strip() != row[k]]
        require(not differences or match['differencesConfirmed'], '请确认原资料与产品档案差异', 'PRODUCT_MAPPING_REQUIRED',409)
        require('unit' not in differences or match['quantityConfirmed'], '单位不同，请确认数量', 'UNIT_CONFLICT',409)
        require(row['itemCode'] or match['explicitSelection'], '无编码产品须显式选择档案', 'PRODUCT_MAPPING_REQUIRED',409)
    require(lines == sorted(lines,key=lambda r:(r['lineNo'],r['sourceLineId'])), '执行行顺序不正确')
    require(payload['requestedDueDate'] == min(row['requestedDueDate'] for row in lines), '表头交期须等于最早逐行交期')
    attachments = payload['attachments']
    require(isinstance(attachments,list) and len(attachments)<=100, '附件最多100项','PAYLOAD_TOO_LARGE',413)
    attachment_ids=set()
    for attachment in attachments:
        obj(attachment,['attachmentId','filename','contentType','size','sha256','purpose','sourceLineIds'])
        for key, maximum in (('attachmentId',128),('filename',255),('contentType',160)): text(attachment[key],key,maximum)
        version(attachment['size'],'size')
        require(bool(re.fullmatch('[0-9a-f]{64}',attachment['sha256'])), '附件摘要无效')
        require(attachment['purpose'] in ('sales_task','sales_contract','drawing','supplement'), '附件用途无效')
        require(isinstance(attachment['sourceLineIds'],list) and set(attachment['sourceLineIds']) <= ids, '附件行关联无效')
        require(attachment['attachmentId'] not in attachment_ids,'附件身份重复')
        attachment_ids.add(attachment['attachmentId'])
    require(attachments == sorted(attachments,key=lambda a:a['attachmentId']), '附件顺序不正确')
    return payload


def validate_release(release):
    obj(release, ['contractVersion','releaseId','sourceApp','sourceOrderId','sourceOrderNumber','sourceRevision',
                 'sourceUpdatedAt','action','publishedAt','publishedBy','payload','contentSignature'], ['returnResolution'])
    require(release['contractVersion']==VERSION and release['sourceApp']=='production-order-new', '契约或来源应用不匹配')
    for key in ('releaseId','sourceOrderId'): ident(release[key],key)
    text(release['sourceOrderNumber'],'sourceOrderNumber',128)
    version(release['sourceRevision'])
    for key in ('sourceUpdatedAt','publishedAt'): timestamp(release[key],key)
    operator(release['publishedBy'])
    require(release['action'] in ('upsert','withdraw','cancel'),'发布动作无效')
    if release['action']=='upsert': validate_payload(release['payload'])
    else:
        payload = obj(release['payload'], ['companySubjectId','reason','effectiveAt'])
        text(payload['companySubjectId'],'companySubjectId',128); text(payload['reason'],'reason',2000)
        timestamp(payload['effectiveAt'],'effectiveAt')
        require('returnResolution' not in release,'撤回不能携带重新提交信息')
    if 'returnResolution' in release:
        resolution=obj(release['returnResolution'], ['returnId','returnEventId','returnedReleaseId','returnedSourceRevision','resolutionNote'])
        for key in ('returnId','returnEventId','returnedReleaseId'): ident(resolution[key],key)
        version(resolution['returnedSourceRevision']); text(resolution['resolutionNote'],'resolutionNote',2000)
    require(signature(release)==release['contentSignature'],'发布摘要不一致','SNAPSHOT_CONFLICT',409)
    return release
