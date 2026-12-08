"""Shared supplier creation and filtered material-directory export."""
from itertools import islice

from rest_framework import serializers as s
from rest_framework.views import APIView

from ..access.queries import context
from ..audit.services import log
from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..settings.policy import option_value
from ..settings.resolver import effective_data
from ..shared.errors import require
from ..shared.serializers import CommandSerializer, StrictSerializer
from ..shared.services import check_version, touch
from ..shared.views import item_response, validated
from . import material_directory
from .export_views import download
from .supply_serializers import MaterialQuery
from .supply_services import execute
from .company_scope import directory_changed, enabled, lock_directory, next_code
from .directory_models import SupplierRegion
from ..catalogs.directory_client import company_subject, company_subjects


class SupplierCreateInput(StrictSerializer):
    operationId = s.UUIDField()
    code = s.CharField(max_length=64, required=False)
    companySubjectId = s.CharField(max_length=128, required=False)
    regionPrefix = s.CharField(max_length=32, required=False)
    name = s.CharField(max_length=255)
    contactName = s.CharField(max_length=100, allow_blank=True, default="")
    contactPhone = s.CharField(max_length=100, allow_blank=True, default="")
    taxNumber = s.CharField(max_length=80, allow_blank=True, default="")
    address = s.CharField(max_length=2000, allow_blank=True, default="")
    cooperationStatus = s.CharField(max_length=64)


class SupplierOwnershipInput(CommandSerializer):
    operationId = s.UUIDField()
    companySubjectId = s.CharField(max_length=128)


def create_supplier(ctx, data):
    def save():
        lock_directory()
        use_companies = enabled()
        records = Supplier.objects.all()
        fields = {}
        if use_companies:
            require(data.get("companySubjectId") and data.get("regionPrefix"), "请选择供应商所属公司和编码地区")
            subject = company_subject(data["companySubjectId"])
            fields = {"company_subject_id": data["companySubjectId"],
                      "company_name": subject.get("companyName") or subject["name"], "region_prefix": data["regionPrefix"]}
            records = records.filter(company_subject_id=fields["company_subject_id"])
            code = next_code(data["regionPrefix"])
        else:
            code = data.get("code")
            require(code, "请填写供应商编码")
            require(not Supplier.objects.filter(code__iexact=code).exists(),
                    "供应商编码已存在，请使用现有供应商", code="SUPPLIER_CODE_EXISTS", status=409)
        require(not records.filter(name__iexact=data["name"]).exists(),
                "供应商名称已存在，请使用现有供应商", code="SUPPLIER_NAME_EXISTS", status=409)
        if data.get("taxNumber"):
            require(not records.filter(tax_number__iexact=data["taxNumber"]).exists(),
                    "供应商税号已存在，请核对现有供应商", code="SUPPLIER_TAX_EXISTS", status=409)
        status = option_value(None, "supplier.statuses", data["cooperationStatus"], allow_blank=False)
        status_key = next(row["id"] for row in effective_data()["supplier"]["statuses"] if row["label"] == status)
        supplier = Supplier.objects.create(code=code, name=data["name"], **fields,
            contact_name=data["contactName"], contact_phone=data["contactPhone"],
            tax_number=data["taxNumber"], address=data["address"], created_by_user_id=ctx.user_id)
        profile = SupplierLedgerProfile.objects.create(supplier=supplier, ledger=None,
            cooperation_status=status, cooperation_status_key=status_key, created_by_user_id=ctx.user_id)
        if use_companies:
            directory_changed()
        log(ctx, supplier, "supplier.created", {"code": supplier.code, "name": supplier.name,
            "profileId": profile.pk, "cooperationStatus": status}, object_type="supplier")
        return {"id": str(supplier.pk), "supplierId": str(supplier.pk), "profileId": str(profile.pk),
                "code": supplier.code, "name": supplier.name, "cooperationStatus": status}
    return execute(ctx, {"kind": "supplier-create", **data}, save)


class SupplierCollection(APIView):
    def get(self, request):
        context(request).require_business()
        result = {"cooperationStatuses": [row["label"] for row in
                  effective_data()["supplier"]["statuses"] if row.get("enabled", True)]}
        if enabled():
            result["companies"] = [{"id": str(row["id"]), "name": row["companyName"],
                                    "pinyin": row.get("pinyin", ""), "pinyinInitials": row.get("pinyinInitials", "")}
                                   for row in company_subjects()]
            result["regions"] = list(SupplierRegion.objects.order_by("prefix").values("prefix", "label"))
        return item_response(result)

    def post(self, request):
        return item_response(create_supplier(context(request), validated(SupplierCreateInput, request)), status=201)


class SupplierOwnership(APIView):
    def patch(self, request, pk):
        ctx = context(request)
        require(ctx.can_manage_settings, "需要采购应用管理员权限", status=403)
        data = validated(SupplierOwnershipInput, request)

        def save():
            lock_directory()
            require(enabled(), "供应商公司目录尚未启用", status=409)
            supplier = Supplier.objects.select_for_update().filter(pk=pk).first()
            require(supplier, "供应商不存在或已删除", status=404)
            check_version(supplier, data["expectedVersion"])
            subject_id = data["companySubjectId"]
            subject = company_subject(subject_id)
            same_company = Supplier.objects.filter(company_subject_id=subject_id).exclude(pk=pk)
            require(not same_company.filter(name__iexact=supplier.name).exists(), "目标公司已有同名供应商", status=409)
            if supplier.tax_number:
                require(not same_company.filter(tax_number__iexact=supplier.tax_number).exists(), "目标公司已有同税号供应商", status=409)
            if supplier.company_subject_id and subject_id != supplier.company_subject_id:
                from .supplier_deletion import references
                profiles = list(SupplierLedgerProfile.objects.filter(supplier=supplier).values_list("pk", flat=True))
                require(not references(supplier, profiles), "供应商已有来源或业务引用，请保留原档案并维护目标公司档案", status=409)
            previous = supplier.company_subject_id
            supplier.company_subject_id = subject_id
            supplier.company_name = subject.get("companyName") or subject["name"]
            touch(supplier, ctx)
            directory_changed()
            log(ctx, supplier, "supplier.company_changed", {"from": previous, "to": subject_id}, object_type="supplier")
            from .supply_queries import supplier_row
            return supplier_row(supplier)

        return item_response(execute(ctx, {"kind": "supplier-ownership", "supplierId": str(pk), **data}, save))


class MaterialDirectoryExport(APIView):
    def get(self, request):
        serializer = MaterialQuery(data=dict(request.query_params.items()))
        serializer.is_valid(raise_exception=True)
        groups, supplies = material_directory.query(context(request), serializer.validated_data)

        def rows():
            yield ["物料编码", "物料名称", "规格型号", "单位", "供应商家数", "启用供应商家数",
                   "物料状态", "供应商", "含税参考价（元）", "价格日期", "供货类型", "供货状态"]
            iterator = groups.iterator(chunk_size=250)
            while batch := list(islice(iterator, 250)):
                material_directory.prepare_page(batch, supplies)
                for source in batch:
                    group = material_directory.material_row(source)
                    for supply in group["supplies"] or [None]:
                        price = ""
                        if supply:
                            price = supply["referencePrice"] if supply["referencePrice"] is not None else (
                                "待确认" if supply["referencePriceStatus"] == "conflict" else "未维护")
                        yield [group["itemCode"], group["itemName"],
                               " · ".join(filter(None, [group["model"], group["specification"]])), group["unit"],
                               group["supplierCount"], group["enabledSupplierCount"],
                               "正式物料" if group["itemEnabled"] else "物料停用",
                               supply["supplierName"] if supply else "", price,
                               supply["referencePriceDate"] if supply else "",
                               ("普通供货" if supply["kind"] == "purchase" else "委外加工") if supply else "",
                               ("启用" if supply["enabled"] else "停用") if supply else ""]
        return download(rows(), "供应商往来-物料供应商.csv")
