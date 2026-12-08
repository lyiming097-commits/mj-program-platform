"""Immutable upstream delivery instructions; warehouse processing lives on outbound orders."""
from django.db import models
from django.db.models import Q
from ..companies.models import CompanyOwned,CompanyRelated


class SalesDeliveryPush(CompanyOwned):
    sales_request=models.ForeignKey('warehouse_source_documents.SalesRequest',on_delete=models.PROTECT,related_name='delivery_pushes')
    push_no=models.CharField(max_length=128)
    source_revision=models.PositiveIntegerField()
    source_valid=models.BooleanField(default=True)
    pushed_at=models.DateTimeField()
    note=models.TextField(blank=True,default='')
    snapshot_signature=models.CharField(max_length=64)
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)

    class Meta:
        db_table='sales_delivery_pushes'
        constraints=[models.UniqueConstraint(fields=['company','push_no'],name='uq_sales_delivery_push_no')]


class SalesDeliveryPushLine(CompanyRelated):
    delivery_push=models.ForeignKey(SalesDeliveryPush,on_delete=models.CASCADE,related_name='lines')
    sales_request_line=models.ForeignKey('warehouse_source_documents.SalesRequestLine',on_delete=models.PROTECT,related_name='delivery_lines')
    quantity=models.DecimalField(max_digits=20,decimal_places=6)

    class Meta:
        db_table='sales_delivery_push_lines'
        constraints=[models.UniqueConstraint(fields=['delivery_push','sales_request_line'],name='uq_sales_delivery_line'),models.CheckConstraint(condition=Q(quantity__gt=0),name='ck_sales_delivery_quantity')]
