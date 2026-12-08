"""Remote source choices without task detail/BOM/product hydration."""
from django.db.models import Q
from rest_framework import serializers as s
from rest_framework.views import APIView
from rest_framework.response import Response
from ..shared.serializers import StrictSerializer
from ..access.queries import context
from ..access.permissions import visible_tasks

class OptionsInput(StrictSerializer):
    ledgerId = s.UUIDField()
    mode = s.ChoiceField(choices=["contract"],default="contract")
    q = s.CharField(max_length=1000,allow_blank=True,default="")
    page = s.IntegerField(min_value=1,default=1)
    pageSize = s.IntegerField(min_value=1,max_value=100,default=50)
    ids = s.CharField(max_length=5000,allow_blank=True,default="")
    def validate_ids(self,value):
        return [str(s.UUIDField().run_validation(v)) for v in value.split(",") if v]

class TaskOptionsView(APIView):
    def get(self,request):
        params = OptionsInput(data=request.query_params.dict());params.is_valid(raise_exception=True)
        data=params.validated_data
        ctx=context(request);ctx.require_business()
        query=visible_tasks(ctx).filter(ledger_id=data["ledgerId"], received_at__isnull=False).exclude(status="cancelled")
        if data["ids"]:
            query=query.filter(pk__in=data["ids"])
        elif data["q"]:
            query=query.filter(Q(number__icontains=data["q"])|Q(title__icontains=data["q"]))
        total=query.count();start=(data["page"]-1)*data["pageSize"]
        items=[dict(value=str(t.pk),label=t.title,description=t.number,id=str(t.pk),number=t.number,name=t.title) for t in query.only("id","number","title").order_by("-created_at","id")[start:start+data["pageSize"]]]
        return Response(dict(ok=True,items=items,page=data["page"],pageSize=data["pageSize"],total=total))
