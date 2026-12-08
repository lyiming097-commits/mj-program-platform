import csv
import io
import math
from django.http import HttpResponse
from rest_framework.views import APIView
from ..access.queries import context
from ..shared.views import item_response, validated
from .return_serializers import ReturnInput, ReturnAction, ReturnQuery
from .return_queries import controls_query, consistent_read, rows_for, visible_controls
from .return_services import save_control, followup, require_control


def params(request):
    serializer=ReturnQuery(data=dict(request.query_params.items()))
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class ReturnControls(APIView):
    def get(self,request):
        ctx=context(request);data=params(request)
        with consistent_read() as at:
            query=controls_query(ctx,data);total=query.count();size=data['pageSize'];pages=max(1,math.ceil(total/size));page=min(data['page'],pages)
            rows=rows_for(query[(page-1)*size:page*size],at)
            return item_response({'items':rows,'total':total,'page':page,'pageSize':size,'totalPages':pages,'statisticsAt':at.isoformat()})
    def post(self,request):
        return item_response(save_control(context(request),validated(ReturnInput,request)),status=201)


class ReturnControlDetail(APIView):
    def get(self,request,pk):
        ctx=context(request)
        with consistent_read() as at:
            row=require_control(ctx,pk)
            # Supplier is fetched in the same consistent read as the calculation.
            return item_response(rows_for([row],at,include_history=True)[0])
    def put(self,request,pk):
        return item_response(save_control(context(request),validated(ReturnInput,request),pk))


class ReturnControlFollowups(APIView):
    def post(self,request,pk):
        return item_response(followup(context(request),pk,validated(ReturnAction,request)))


class ReturnControlClose(ReturnControlFollowups):
    def post(self,request,pk):
        data=validated(ReturnAction,request)
        from ..shared.errors import require
        require(data['kind']=='close','关闭操作类型无效')
        return item_response(followup(context(request),pk,data))


class ReturnFilterOptions(APIView):
    def get(self,request):
        ctx=context(request);data=params(request)
        # Candidates span every matching row, not the current page.
        with consistent_read():
            query=controls_query(ctx,{**data,'supplierId':None,'ownerUserId':''})
            suppliers=list(query.order_by('supplier__name','supplier_id').values('supplier_id','supplier__name').distinct())
            names={x['userId']:x.get('name',x['userId']) for x in ctx.employees}
            owners=list(query.order_by('owner_user_id').values_list('owner_user_id',flat=True).distinct())
            return item_response({'suppliers':[{'value':str(x['supplier_id']),'label':x['supplier__name']} for x in suppliers],
                'owners':[{'value':x,'label':names.get(x,x)} for x in owners if x]})


def csv_cell(value):
    value='' if value is None else str(value)
    return "'"+value if value.startswith(('=','+','-','@','\t','\r')) else value


class ReturnExport(APIView):
    def get(self,request):
        ctx=context(request);data=params(request)
        # Fully generate within the read-only consistent transaction, so response
        # disconnects cannot leave a streaming generator holding a database txn.
        output=io.StringIO(newline='');output.write('\ufeff');writer=csv.writer(output)
        writer.writerow(['供应商','联系人','联系方式','物料名称','物料代码','约定返还数量','模具费','合同签订时间','合同附件','负责人','当前数量','统计时间','备注','分类','约定返还金额','已登记返还金额','单位','累计采购物料','状态'])
        names={x['userId']:x.get('name',x['userId']) for x in ctx.employees}
        with consistent_read() as at:
            query=controls_query(ctx,data);last=None
            while True:
                batch=list((query.filter(Q(created_at__lt=last[0]) | Q(created_at=last[0],id__lt=last[1])) if last else query)[:200])
                if not batch:break
                for row in rows_for(batch,at):
                    values=[row['supplierName'],row['contactName'],row['contactPhone'],row['itemName'],row['itemCode'],row['quantityLimit'] or row['conditionText'],row['mouldFee'],row['contractDate'],'；'.join(a['filename'] for a in row['attachments']),names.get(row['ownerUserId'],row['ownerUserId']),row['currentQuantity'] if row['currentQuantity'] is not None else ('待关联' if row['calculationStatus']=='unlinked' else '待核对'),row['statisticsAt'],row['basis'],row['returnCategory'],row['returnAmount'],row['returnedAmount'],row['unit'],'；'.join(x['code']+' '+x['name'] for x in row['materials']),row['summaryStatus']]
                    writer.writerow([csv_cell(x) for x in values])
                last=(batch[-1].created_at,batch[-1].pk)
        response=HttpResponse(output.getvalue(),content_type='text/csv; charset=utf-8')
        response['Content-Disposition']='attachment; filename="supplier-return-controls.csv"';return response

from django.db.models import Q
