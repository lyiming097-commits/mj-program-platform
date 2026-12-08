from django.db import IntegrityError, transaction
from rest_framework.views import APIView
from ..shared.views import ScopedReadView, page_response, item_response
from .queries import catalog_detail
from .models import (
    Ledger,
    ProductSeries,
    CatalogProduct,
    Item,
    Supplier,
    SupplierLedgerProfile,
)
from ..shared.errors import require
from rest_framework.response import Response
from ..settings.policy import match_supplier
from ..access.queries import context
from ..shared.services import check_version
from ..audit.services import log
from .directory_client import company_subject, company_subjects
from .serializers import LedgerCreateInput, LedgerUpdateInput

MODELS = {
    "ledgers": Ledger,
    "series": ProductSeries,
    "products": CatalogProduct,
    "items": Item,
    "suppliers": Supplier,
    "supplier-profiles": SupplierLedgerProfile,
}


def _require_ledger_admin(request):
    ctx = context(request)
    require(
        ctx.can_manage_settings,
        "需要应用管理员权限才能维护账套主数据",
        code="APP_ADMIN_REQUIRED",
        status=403,
    )
    return ctx


def _ledger_payload(row, ctx):
    data = catalog_detail(row, ctx)
    snapshot = row.subject_snapshot if isinstance(row.subject_snapshot, dict) else {}
    data.update({
        "subjectName": str(snapshot.get("name") or snapshot.get("companyName") or row.name or ""),
        "subjectSnapshot": snapshot,
    })
    return data


def _subject_values(subject_id):
    subject = company_subject(subject_id)
    name = str(subject.get("name") or subject.get("companyName") or "").strip()
    require(name, "Auth 主体目录未返回公司名称", code="SUBJECT_INVALID", status=400)
    return name, subject


def _ensure_unique(code, subject_id, *, exclude=None):
    rows = Ledger.objects.all()
    if exclude is not None:
        rows = rows.exclude(pk=exclude)
    require(not rows.filter(code=code).exists(), "账套编号已存在", code="LEDGER_CODE_EXISTS", status=409)
    require(not rows.filter(subject_id=subject_id).exists(), "该公司主体已绑定其他账套", code="LEDGER_SUBJECT_EXISTS", status=409)


class LedgerManagementCollectionView(APIView):
    """Platform-level ledger master data; procurement settings remain separate."""

    def get(self, request):
        ctx = _require_ledger_admin(request)
        query = Ledger.objects.all().order_by("name", "code", "id")
        term = request.query_params.get("q", "").strip()
        if term:
            from django.db.models import Q
            query = query.filter(Q(code__icontains=term) | Q(name__icontains=term) | Q(subject_id__icontains=term))
        return page_response(request, query, lambda row: _ledger_payload(row, ctx))

    def post(self, request):
        ctx = _require_ledger_admin(request)
        serializer = LedgerCreateInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        code = values["code"].strip()
        subject_id = values["subjectId"].strip()
        name, snapshot = _subject_values(subject_id)
        _ensure_unique(code, subject_id)
        try:
            with transaction.atomic():
                row = Ledger.objects.create(
                    code=code,
                    name=name,
                    subject_id=subject_id,
                    subject_snapshot=snapshot,
                    enabled=values.get("enabled", True),
                    created_by_user_id=ctx.user_id,
                )
                log(ctx, row, "ledger.created", {"code": code, "subjectId": subject_id}, object_type="ledger")
        except IntegrityError as exc:
            raise IntegrityError from exc
        return item_response(_ledger_payload(row, ctx), status=201)


class LedgerManagementDetailView(APIView):
    def put(self, request, pk):
        return self._update(request, pk)

    def patch(self, request, pk):
        return self._update(request, pk)

    def _update(self, request, pk):
        ctx = _require_ledger_admin(request)
        serializer = LedgerUpdateInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        with transaction.atomic():
            row = Ledger.objects.select_for_update().filter(pk=pk).first()
            require(row is not None, "账套不存在", code="LEDGER_NOT_FOUND", status=404)
            check_version(row, values["expectedVersion"])
            next_code = values.get("code", row.code).strip()
            next_subject_id = values.get("subjectId", row.subject_id).strip()
            changes = {}
            if next_code != row.code or next_subject_id != row.subject_id:
                _ensure_unique(next_code, next_subject_id, exclude=row.pk)
            if next_subject_id != row.subject_id:
                name, snapshot = _subject_values(next_subject_id)
                row.name = name
                row.subject_id = next_subject_id
                row.subject_snapshot = snapshot
                changes.update({"subjectId": next_subject_id, "subjectName": name})
            if next_code != row.code:
                row.code = next_code
                changes["code"] = next_code
            if "enabled" in values and values["enabled"] != row.enabled:
                row.enabled = values["enabled"]
                changes["enabled"] = row.enabled
            require(changes, "账套没有发生变化")
            row.row_version += 1
            row.updated_by_user_id = ctx.user_id
            row.save(update_fields=["code", "name", "subject_id", "subject_snapshot", "enabled", "row_version", "updated_by_user_id", "updated_at"])
            log(ctx, row, "ledger.updated", changes, object_type="ledger")
        return item_response(_ledger_payload(row, ctx))


class CompanySubjectDirectoryView(APIView):
    """Search the Auth-owned company subject directory for the ledger drawer."""

    def get(self, request):
        _require_ledger_admin(request)
        term = request.query_params.get("q", "").strip()
        return Response({
            "ok": True,
            "items": [
                {"value": str(row.get("id")), "label": str(row.get("companyName") or ""),
                 "description": str(row.get("id")), "pinyin": str(row.get("pinyin") or ""),
                 "pinyinInitials": str(row.get("pinyinInitials") or "")}
                for row in company_subjects(term)
                if isinstance(row, dict) and row.get("id") and row.get("companyName")
            ],
        })


class CatalogView(ScopedReadView):
    serialize = staticmethod(catalog_detail)

    def get(self, request, resource, pk=None):
        self.ledger_scoped = resource != "supplier-profiles"
        if resource == "suppliers" and request.query_params.get("match") == "exact" and not pk:
            from ..access.queries import context
            from ..shared.services import find
            ctx = context(request)
            ctx.require_business()
            ledger_id = request.query_params.get("ledgerId")
            require(ledger_id and ledger_id != "all", "请选择具体账套", code="LEDGER_REQUIRED")
            from uuid import UUID
            try:
                ledger_id = UUID(str(ledger_id))
            except (ValueError, TypeError, AttributeError):
                require(False, "账套标识无效", code="LEDGER_INVALID")
            ledger = find(Ledger, ledger_id)
            require(ledger.enabled, "账套已停用")
            return Response({"ok": True, **match_supplier(ledger.pk, code=request.query_params.get("code"), name=request.query_params.get("name"), tax_number=request.query_params.get("taxNumber"))})
        def query(ctx):
            ctx.require_business()
            result = MODELS[resource].objects.all()
            q = request.query_params.get("q", "").strip()
            if resource == "items":
                from django.db.models import Q
                from uuid import UUID
                products_only = request.query_params.get("salesProducts") == "true"
                result = result.select_related("product_binding")
                if products_only:
                    result = result.filter(product_binding__status="ready", product_binding__deleted=False)
                if q:
                    result = result.filter(Q(product_binding__source_snapshot__name__icontains=q) | Q(product_binding__source_snapshot__model__icontains=q) | Q(product_binding__source_snapshot__brand__icontains=q) | Q(code__icontains=q) | Q(name__icontains=q) | Q(model__icontains=q) | Q(brand__icontains=q))
                if "enabled" in request.query_params:
                    require(request.query_params["enabled"] in ["true", "false"], "启用状态无效")
                    if not products_only:
                        result = result.filter(enabled=request.query_params["enabled"] == "true")
                for key in ["code", "name", "unit"]:
                    if key in request.query_params:
                        field = f"product_binding__source_snapshot__{key}" if products_only else key
                        result = result.filter(**{field: request.query_params[key]})
                if "ids" in request.query_params:
                    ids = request.query_params["ids"].split(",")
                    require(0 < len(ids) <= 100, "单次最多查询 100 条物料")
                    try:
                        ids = [UUID(value) for value in ids]
                    except (ValueError, TypeError):
                        require(False, "物料标识无效")
                    result = result.filter(pk__in=ids)
            elif q and any(f.name == "name" for f in result.model._meta.fields):
                result = result.filter(name__icontains=q)
            return result

        self.query = query
        response = super().get(request, pk)
        if resource == "items" and isinstance(response.data, dict):
            response.data["capabilities"] = {"salesProductCatalog": 1}
        return response
