"""Strict envelopes protect internal APIs from malformed or ambiguous identities."""
from rest_framework import serializers as s
from ..shared.serializers import StrictSerializer, Quantity
from ..shared.errors import require

class Item(StrictSerializer):
    code=s.CharField(max_length=128)
    name=s.CharField(max_length=255)
    unit=s.CharField(max_length=32)
    model=s.CharField(max_length=500,allow_blank=True,required=False)
    supply=s.ChoiceField(choices=['make','buy','outsource','pending'],required=False)
    quantity=Quantity(min_value='0.000001',required=False)

class Input(StrictSerializer):
    runLineId=s.UUIDField()
    quantity=Quantity(min_value='0.000001')
    item=Item()

class Output(StrictSerializer):
    sourceLineId=s.CharField(max_length=200)
    kind=s.ChoiceField(choices=['production','assembly'])
    item=Item()
    quantity=Quantity(min_value='0.000001')
    levelPath=s.CharField(max_length=255,allow_blank=True,required=False)
    inputs=Input(many=True,max_length=10000)

class Source(StrictSerializer):
    ledgerId=s.UUIDField()
    taskId=s.UUIDField()
    productId=s.UUIDField()
    splitKey=s.CharField(max_length=128,allow_blank=True)
    orderNumber=s.CharField(max_length=128)
    contractName=s.CharField(max_length=255,allow_blank=True)
    product=Item()
    productDueDate=s.DateField()
    compilerUserId=s.CharField(max_length=64)
    compilerName=s.CharField(max_length=255)
    taskType=s.ChoiceField(choices=['standard','custom'])
    purposes=s.ListField(child=s.CharField(max_length=100),min_length=1,max_length=20)
    outputs=Output(many=True,max_length=10000)

    def validate(self,data):
        require('quantity' in data['product'],'产品数量必填')
        require(len({r['sourceLineId'] for r in data['outputs']})==len(data['outputs']),'来源明细重复')
        for row in data['outputs']:
            require(len({r['runLineId'] for r in row['inputs']})==len(row['inputs']),'同明细用料身份重复')
        return data

class Execution(StrictSerializer):
    id=s.UUIDField()
    workshop=s.ChoiceField(choices=['sheet','wood','assembly','electronics'])
    segment=s.IntegerField(min_value=0,max_value=63)
    positions=s.ListField(child=s.IntegerField(min_value=0,max_value=63),min_length=1,max_length=64)

class Header(StrictSerializer):
    number=s.CharField(max_length=128)
    leaderUserId=s.CharField(max_length=64)
    leaderName=s.CharField(max_length=255)
    groupId=s.UUIDField(allow_null=True,required=False)
    groupEnabled=s.BooleanField(required=False)

class Material(StrictSerializer):
    runLineId=s.UUIDField()
    item=Item()
    quantity=Quantity(min_value=0)
    taskId=s.UUIDField()
    feedingLineId=s.UUIDField()
    routePosition=s.IntegerField(min_value=0,max_value=63)
    claims=s.ListField(child=s.DictField(),max_length=10000)

class Line(StrictSerializer):
    sourceLineId=s.CharField(max_length=200)
    kind=s.ChoiceField(choices=['production','assembly'])
    quantity=Quantity(min_value='0.000001')
    productionNumber=s.CharField(max_length=128)
    route=s.DictField()
    materialReadyDate=s.DateField(allow_null=True)
    materials=Material(many=True,max_length=10000)
    executions=Execution(many=True,allow_empty=False,max_length=64)

class Batch(StrictSerializer):
    batchId=s.UUIDField()
    documentDate=s.DateField()
    lines=Line(many=True,allow_empty=False,max_length=1000)
    sheets=s.DictField(child=Header())

class Actor(StrictSerializer):
    userId=s.CharField(max_length=64)
    actorUserId=s.CharField(max_length=64,required=False)

class CancelPrepare(StrictSerializer):
    operationId=s.UUIDField()
    batchId=s.UUIDField()
    expectedVersion=s.CharField(max_length=32)
    taskVersions=s.DictField(child=s.CharField(max_length=32))
    reason=s.CharField(max_length=2000)
    actor=Actor()

class CancelFinalize(StrictSerializer):
    operationId=s.UUIDField()
    batchId=s.UUIDField()
    cancellationOperationId=s.UUIDField()
    materialProof=s.BooleanField()

class CancelAbort(StrictSerializer):
    operationId=s.UUIDField()
    batchId=s.UUIDField()
    cancellationOperationId=s.UUIDField()
    reason=s.CharField(max_length=2000)
    actor=Actor()


class SourceStatus(StrictSerializer):
    operationId=s.UUIDField()
    sourceApp=s.ChoiceField(choices=['procurement-management'])
    externalId=s.CharField(max_length=200)
    sourceRevision=s.IntegerField(min_value=1)
    sourceSignature=s.RegexField(r'^[0-9a-f]{64}$')


class SourceWithdraw(SourceStatus):
    expectedFingerprint=s.RegexField(r'^[0-9a-f]{64}$')
    reason=s.CharField(max_length=2000)
    actor=Actor()


def validate(action,data):
    source_schema={'source-status':SourceStatus,'source-withdraw':SourceWithdraw}.get(action)
    if source_schema:
        serializer=source_schema(data=data);serializer.is_valid(raise_exception=True)
    schema={'source-context':Source,'release-conditions':Source,'batches':Batch}.get(action)
    if schema:
        serializer=schema(data=data['payload']);serializer.is_valid(raise_exception=True)
    cancel_schema={'cancel-prepare':CancelPrepare,'cancel-finalize':CancelFinalize,'cancel-abort':CancelAbort}.get(action)
    if cancel_schema:
        serializer=cancel_schema(data=data);serializer.is_valid(raise_exception=True)
    if action=='batches':
        for line in data['payload']['lines']:
            route=line['route']
            require(isinstance(route.get('steps'),list) and route.get('steps') and 'routeVersion' in route,'冻结路线格式无效')
            for step in route['steps']:
                require(isinstance(step,dict) and step.get('name') and step.get('workshopCode') in ('wood','sheet','assembly','electronics') and type(step.get('routePosition')) is int,'冻结工序格式无效')
    if action=='materials':
        require(type(data.get('revision')) is int and data['revision']>0 and isinstance(data.get('facts'),dict),'材料版本和事实无效')
        for fact in data['facts'].values():
            require(isinstance(fact,dict) and type(fact.get('sourceActive')) is bool and isinstance(fact.get('reasons'),list),'材料事实格式无效')
            Quantity(min_value=0).run_validation(fact.get('readyQuantity'))
            if 'assemblyKitQuantity' in fact:Quantity(min_value=0).run_validation(fact['assemblyKitQuantity'])
            require(isinstance(fact.get('warehouseRequests',[]),list),'仓储事实格式无效')
            for row in fact.get('warehouseRequests',[]):
                require(isinstance(row,dict) and all(k in row for k in ('kind','status','companyId','syncError','warehouseSnapshot')) and isinstance(row['warehouseSnapshot'],dict),'仓储事实字段不完整')
            if fact.get('materialReadyDate'):
                s.DateField().run_validation(fact['materialReadyDate'])
