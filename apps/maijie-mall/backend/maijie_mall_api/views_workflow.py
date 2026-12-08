import io
import json
from pathlib import Path
from urllib.parse import quote

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone

from .api_utils import (
    ApiError, api_view, audit, body, can_access_all_temp_products, can_manage, clean_text, current_user,
    date_or_none, decimal_or_none, int_or_none, json_value, method, ok, permission_codes,
    require_permission,
)
from .models import (
    AppUser, Category, PresalesRecord, Product, Task, TempProduct,
    TempProductConversionRequest,
)
from .product_archive_promotion import (
    ProductArchivePromotionError,
    submit_conversion_to_product_archive,
)
from .serializers import (
    category_order_path, category_path, task_out, temp_product_optional_product_map,
    temp_product_out,
)
from .task_sync import (
    TASK_PRIORITIES, TASK_STATUSES, close_conversion_task, normalize_task_status,
    recalculate_presales_completion, sync_conversion_request_to_task, sync_task_to_presales_record,
)
from .temp_product_compat import effective_archive_parameters
from .temp_product_fields import (
    normalize_gross_weight,
    normalize_optional_product_archive_ids,
    normalize_package_size,
    PRODUCT_LIFECYCLE_OPTIONS,
)
from .search_utils import filter_queryset_search
from .conversion_contract import create_conversion_request


@api_view
def tasks(request, task_id=None):
    user = current_user(request)
    query = Task.objects.select_related("opportunity", "created_by", "assigned_to")
    mine_only = request.GET.get("mine") in {"1", "true", "True"}
    if mine_only or not can_manage(user):
        query = query.filter(Q(assigned_to=user) | Q(created_by=user))
    if request.method == "GET":
        status = request.GET.get("status", "").strip()
        if status:
            query = query.filter(status=status)
        return ok([task_out(item) for item in query.order_by("status", "due_date", "-created_at")])
    payload = body(request)
    if request.method == "POST":
        assigned_to = AppUser.objects.filter(pk=int_or_none(payload.get("assigned_to"))).first() or user
        item = Task.objects.create(
            opportunity_id=int_or_none(payload.get("opportunity_id")),
            title=clean_text(payload.get("title"), 200),
            content=str(payload.get("content") or ""),
            due_date=date_or_none(payload.get("due_date")),
            priority=str(payload.get("priority") or "normal") if str(payload.get("priority") or "normal") in TASK_PRIORITIES else "normal",
            status=normalize_task_status(payload.get("status")),
            task_type=str(payload.get("task_type") or "manual"),
            reference_type=str(payload.get("reference_type") or ""),
            reference_id=int_or_none(payload.get("reference_id")),
            workflow_node=str(payload.get("workflow_node") or ""),
            created_by=user,
            assigned_to=assigned_to,
            history=[{"action": "create", "operator": user.name, "at": timezone.now().isoformat()}],
        )
        if not item.title:
            raise ApiError("任务标题不能为空", 422)
        return ok(task_out(item), "任务已创建", 201)
    item = query.filter(pk=task_id).first()
    if not item:
        raise ApiError("任务不存在或无权访问", 404, "NOT_FOUND")
    if request.method == "PUT":
        for field in ("title", "content"):
            if field in payload:
                setattr(item, field, clean_text(payload[field], 200) if field == "title" else str(payload[field] or ""))
        if "priority" in payload:
            priority = str(payload["priority"] or "normal")
            if priority not in TASK_PRIORITIES:
                raise ApiError("任务优先级不正确", 422, "INVALID_TASK_PRIORITY")
            item.priority = priority
        if "status" in payload:
            status = str(payload["status"] or "")
            if status not in TASK_STATUSES:
                raise ApiError("任务状态不正确", 422, "INVALID_TASK_STATUS")
            item.status = status
        if "due_date" in payload:
            item.due_date = date_or_none(payload["due_date"])
        if "opportunity_id" in payload and item.task_type == "manual":
            item.opportunity_id = int_or_none(payload["opportunity_id"])
        if not item.title:
            raise ApiError("任务标题不能为空", 422)
        history = list(item.history or [])
        history.append({"action": "update", "status": item.status, "operator": user.name, "at": timezone.now().isoformat()})
        item.history = history
        item.save()
        sync_task_to_presales_record(item)
        return ok(task_out(item), "任务已更新")
    if request.method == "DELETE":
        if item.task_type == "manual":
            item.delete()
            return ok(None, "任务已删除")
        if (
            item.task_type == "presales_workflow"
            and item.reference_type == "presales_record"
            and item.reference_id
            and item.opportunity_id
        ):
            opportunity = item.opportunity
            with transaction.atomic():
                PresalesRecord.objects.filter(
                    id=item.reference_id,
                    kind="task",
                    opportunity=opportunity,
                ).delete()
                item.delete()
                recalculate_presales_completion(opportunity)
            return ok(None, "任务及项目节点记录已删除")
        raise ApiError("系统任务不能直接删除", 409, "SYSTEM_TASK_DELETE_FORBIDDEN")
    raise ApiError("请求方法不受支持", 405)


TEMP_FIELDS = (
    "name", "full_name", "kingdee_code", "lifecycle", "packaging_method", "configuration_info",
    "sku", "model", "brand", "category", "unit", "supplier", "purchase_cycle", "tags",
    "usage_guide", "description", "specs", "internal_remark", "image_url", "conversion_note", "remark",
)

# Keep this list aligned with the visible required fields on Product Archive's
# "新增产品" form. Commercial fields (price, media, parameters, packaging,
# weight, and optional products) remain optional during conversion. Kingdee
# code may be empty while saving a draft, but is required for promotion.
TEMP_REVIEW_REQUIRED_FIELDS = (
    ("name", "产品简称"),
    ("full_name", "产品名称"),
    ("kingdee_code", "金蝶代码"),
    ("brand", "品牌"),
    ("model", "规格型号"),
    ("unit", "单位"),
    ("lifecycle", "生命周期"),
)


def _temp_category_path(item):
    path = []
    current = item.target_category
    while current is not None:
        path.append(current)
        current = current.parent
    return list(reversed(path))


def _require_temp_review_fields(item):
    lifecycle = str(item.lifecycle or "").strip()
    missing = [
        label for field, label in TEMP_REVIEW_REQUIRED_FIELDS
        if not str(getattr(item, field) or "").strip()
    ]
    if len(_temp_category_path(item)) not in (3, 4):
        missing.append("完整三级分类")
    if missing:
        raise ApiError(
            f"提交审核前请补齐：{'、'.join(missing)}",
            422,
            "TEMP_PRODUCT_REVIEW_FIELDS_REQUIRED",
        )
    if lifecycle not in PRODUCT_LIFECYCLE_OPTIONS:
        options = "、".join(PRODUCT_LIFECYCLE_OPTIONS)
        raise ApiError(
            f"生命周期必须选择产品档案支持的值：{options}",
            422,
            "INVALID_LIFECYCLE",
        )
    normalize_package_size(item.package_size)
    normalize_gross_weight(item.gross_weight)
    normalize_optional_product_archive_ids(item.optional_product_archive_ids)
    incomplete_parameters = [
        index
        for index, row in enumerate(
            effective_archive_parameters(item.archive_parameters, item.specs),
            start=1,
        )
        if isinstance(row, dict)
        and any(str(row.get(key) or "").strip() for key in ("scheme", "tender", "bid"))
        and (
            not str(row.get("tender") or "").strip()
            or not str(row.get("bid") or "").strip()
        )
    ]
    if incomplete_parameters:
        rendered = "、".join(str(index) for index in incomplete_parameters[:10])
        raise ApiError(
            f"第 {rendered} 项参数必须同时填写招标参数和投标参数",
            422,
            "TEMP_PRODUCT_ARCHIVE_PARAMETERS_INCOMPLETE",
        )


def _apply_temp(item, payload):
    # A human-edited product is no longer an exact copy of an imported row.
    if item.pk:
        item.import_fingerprint = ""
    if "product_type" in payload:
        value = payload["product_type"]
        if value is not None and not isinstance(value, str):
            raise ApiError("产品类型（临时）必须是文字", 422, "VALIDATION_ERROR")
        value = (value or "").strip()
        if len(value) > 200:
            raise ApiError("产品类型（临时）最多200字", 422, "VALIDATION_ERROR")
        item.product_type = value
    for field in TEMP_FIELDS:
        if field in payload:
            setattr(item, field, str(payload[field] or "").strip())
    for field in ("target_category_id", "target_mall_catalog_id"):
        if field in payload:
            setattr(item, field, int_or_none(payload[field]))
    for field in ("guide_price", "cost_price"):
        if field in payload:
            setattr(item, field, decimal_or_none(payload[field]))
    if "attrs" in payload:
        item.attrs = json_value(payload["attrs"], [])
    if "archive_parameters" in payload:
        item.archive_parameters = json_value(payload["archive_parameters"], [])
    if "customization_config" in payload:
        item.customization_config = json_value(payload["customization_config"], None)
    if "package_size" in payload:
        item.package_size = normalize_package_size(payload["package_size"])
    if "gross_weight" in payload:
        item.gross_weight = normalize_gross_weight(payload["gross_weight"])
    if "optional_product_archive_ids" in payload:
        item.optional_product_archive_ids = normalize_optional_product_archive_ids(
            payload["optional_product_archive_ids"],
        )
    if not item.name:
        raise ApiError("临时产品简称不能为空", 422)


TEMP_PRODUCT_BATCH_IMPORT_HEADERS = (
    "设备名称", "参数", "单位", "品牌", "A1单价", "报价单价", "图片", "型号",
    "产品类型（临时）",
)


def _temp_product_batch_excel_context(workbook):
    """Find the first non-empty worksheet and its header row.

    The template has a title and note above the header, but accepting any
    header row in the first ten rows keeps exported/template workbooks easy to
    edit without making the importer depend on a fixed row number.
    """
    aliases = {
        "name": {"设备名称", "产品简称", "名称"},
        "parameter": {"参数", "产品参数"},
        "unit": {"单位"},
        "brand": {"品牌"},
        "cost_price": {"A1单价", "A1价格", "成本价"},
        "guide_price": {"报价单价", "指导价"},
        "image": {"图片", "图片地址", "图片链接"},
        "model": {"型号", "规格型号"},
        "product_type": {"产品类型（临时）", "产品类型", "产品属性"},
    }
    normalized = {
        field: {"".join(str(alias or "").strip().lower().split()) for alias in values}
        for field, values in aliases.items()
    }
    for sheet in workbook.worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        if not any(any(value not in (None, "") for value in row) for row in rows):
            continue
        for row_index, row in enumerate(rows[:10]):
            header = {}
            for column_index, value in enumerate(row):
                value_key = "".join(str(value or "").strip().lower().split())
                for field, options in normalized.items():
                    if value_key in options and field not in header:
                        header[field] = column_index
                        break
            if "name" in header:
                return sheet, rows, row_index, header
    return None


def _temp_product_batch_parameter_payload(value):
    text = str(value or "").strip()
    if not text:
        return [], ""
    # The product-sales importer already handles numbered lines while keeping
    # slashes inside a parameter value. Reuse that parser for consistent data.
    from .views_sales import _split_excel_parameter_items

    items = _split_excel_parameter_items(text)
    if not items:
        return [], text
    rows = [
        {"id": str(index + 1), "scheme": item, "tender": item, "bid": item}
        for index, item in enumerate(items)
    ]
    return rows, text


def _temp_product_batch_cell(row, header, field):
    index = header.get(field)
    if index is None or index >= len(row):
        return None
    return row[index]


def _temp_product_batch_embedded_images(workbook, package_images):
    result = {}
    for sheet in workbook.worksheets:
        row_images = dict((package_images or {}).get(sheet.title) or {})
        for image in getattr(sheet, "_images", []):
            marker = getattr(getattr(image, "anchor", None), "_from", None)
            if marker is not None:
                row_images.setdefault(int(marker.row) + 1, image)
        if row_images:
            result[sheet.title] = row_images
    return result


def _temp_product_batch_image(entry):
    """Return an image URL or persist an embedded workbook image."""
    from .views_sales import _excel_project_import_image

    return _excel_project_import_image(entry)


@api_view
def temp_product_import_template(request):
    method(request, "GET")
    require_permission(request, "temp_product.edit")

    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "临时商品"
    sheet.sheet_view.showGridLines = False
    thin = Side(style="thin", color="D9E2F0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    title_fill = PatternFill("solid", fgColor="4472C4")
    header_fill = PatternFill("solid", fgColor="DBEAFE")
    title = sheet.cell(row=1, column=1, value="临时商品批量新增")
    title.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
    title.fill = title_fill
    title.alignment = Alignment(horizontal="center", vertical="center")
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(TEMP_PRODUCT_BATCH_IMPORT_HEADERS))
    for column, header in enumerate(TEMP_PRODUCT_BATCH_IMPORT_HEADERS, 1):
        cell = sheet.cell(row=2, column=column, value=header)
        cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1E3A8A")
        cell.fill = header_fill
        cell.border = border
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if header == "图片":
            cell.comment = Comment(
                "请直接粘贴或插入图片到该单元格。",
                "迈杰商城",
            )
    widths = [26, 54, 12, 16, 16, 16, 26, 18, 24]
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[sheet.cell(row=2, column=index).column_letter].width = width
    for column in range(1, len(TEMP_PRODUCT_BATCH_IMPORT_HEADERS) + 1):
        cell = sheet.cell(row=3, column=column)
        cell.border = border
        cell.alignment = Alignment(horizontal="left" if column in {1, 2, 7} else "center", vertical="center", wrap_text=column in {1, 2, 7})
    sheet.freeze_panes = "A3"
    sheet.auto_filter.ref = f"A2:{sheet.cell(row=2, column=len(TEMP_PRODUCT_BATCH_IMPORT_HEADERS)).coordinate}"
    sheet.row_dimensions[1].height = 28
    sheet.row_dimensions[2].height = 30
    sheet.row_dimensions[3].height = 40

    stream = io.BytesIO()
    workbook.save(stream)
    response = HttpResponse(
        stream.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    filename = "迈杰商城-临时商品批量新增模板.xlsx"
    response["Content-Disposition"] = (
        'attachment; filename="maijie-temp-products-template.xlsx"; '
        f"filename*=UTF-8''{quote(filename, safe='')}"
    )
    return response


@api_view
def temp_product_batch_import(request):
    method(request, "POST")
    user = current_user(request)
    require_permission(request, "temp_product.edit")
    uploaded = request.FILES.get("file") or request.FILES.get("excel")
    if not uploaded:
        raise ApiError("请选择要导入的 Excel 文件", 422, "VALIDATION_ERROR")
    if uploaded.size > 200 * 1024 * 1024:
        raise ApiError("Excel 文件不能超过 200MB", 422, "FILE_TOO_LARGE")
    if Path(str(uploaded.name or "")).suffix.lower() != ".xlsx":
        raise ApiError("当前仅支持 .xlsx 文件，请使用标准 Excel 模板", 422, "UNSUPPORTED_FILE_TYPE")

    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    from zipfile import BadZipFile
    from .views_sales import _excel_decimal, _excel_package_cell_images

    try:
        uploaded.seek(0)
        content = uploaded.read()
        package_images = _excel_package_cell_images(content)
        workbook = load_workbook(io.BytesIO(content), read_only=False, data_only=True)
    except (BadZipFile, InvalidFileException, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise ApiError("Excel 文件无法读取，请使用 .xlsx 格式的标准模板", 422, "INVALID_EXCEL") from exc

    context = _temp_product_batch_excel_context(workbook)
    if not context:
        raise ApiError("Excel 中缺少“设备名称”表头", 422, "INVALID_EXCEL")
    sheet, rows, header_index, header = context
    embedded_images = _temp_product_batch_embedded_images(workbook, package_images).get(sheet.title, {})
    created = []
    failures = []
    from .solution_a1_prices import can_edit_a1
    a1_allowed = can_edit_a1(user)
    a1_ignored_count = 0
    data_rows = rows[header_index + 1:]
    if len(data_rows) > 5000:
        raise ApiError("单次最多批量新增 5000 个临时商品", 422, "VALIDATION_ERROR")

    for offset, row in enumerate(data_rows, start=header_index + 2):
        if not row or not any(value not in (None, "") for value in row):
            continue
        name = str(_temp_product_batch_cell(row, header, "name") or "").strip()
        if not name:
            failures.append({"row": offset, "reason": "设备名称不能为空"})
            continue
        cost_raw = _temp_product_batch_cell(row, header, "cost_price")
        guide_raw = _temp_product_batch_cell(row, header, "guide_price")
        cost = _excel_decimal(cost_raw)
        guide = _excel_decimal(guide_raw)
        if not a1_allowed:
            if cost_raw not in (None, ""):
                a1_ignored_count += 1
            cost = None
            cost_raw = None
        if cost_raw not in (None, "") and cost is None:
            failures.append({"row": offset, "name": name, "reason": "A1单价不是有效数字"})
            continue
        if guide_raw not in (None, "") and guide is None:
            failures.append({"row": offset, "name": name, "reason": "报价单价不是有效数字"})
            continue
        if cost is not None and cost < 0:
            failures.append({"row": offset, "name": name, "reason": "A1单价不能小于 0"})
            continue
        if guide is not None and guide < 0:
            failures.append({"row": offset, "name": name, "reason": "报价单价不能小于 0"})
            continue
        parameter_rows, specs = _temp_product_batch_parameter_payload(
            _temp_product_batch_cell(row, header, "parameter"),
        )
        image_entry = {
            "row": row,
            "header": header,
            "embedded_image": embedded_images.get(offset),
            "source_row": offset,
            "source_sheet": sheet.title,
        }
        try:
            image_url = _temp_product_batch_image(image_entry)
            payload = {
                "name": name,
                "full_name": "",
                "unit": str(_temp_product_batch_cell(row, header, "unit") or "台").strip() or "台",
                "brand": str(_temp_product_batch_cell(row, header, "brand") or "").strip(),
                "model": str(_temp_product_batch_cell(row, header, "model") or "").strip(),
                "product_type": str(_temp_product_batch_cell(row, header, "product_type") or "").strip(),
                "cost_price": cost,
                "guide_price": guide,
                "specs": specs,
                "archive_parameters": parameter_rows,
                "image_url": json.dumps([image_url], ensure_ascii=False) if image_url else "[]",
            }
            with transaction.atomic():
                item = TempProduct(created_by=user)
                _apply_temp(item, payload)
                item.save()
            created.append({"id": item.id, "name": item.name})
        except (ApiError, OSError, ValueError, TypeError) as exc:
            failures.append({"row": offset, "name": name, "reason": str(exc) or "该行保存失败"})

    if not created and not failures:
        raise ApiError("Excel 中没有可导入的商品行", 422, "VALIDATION_ERROR")

    return ok({
        "created": created,
        "created_count": len(created),
        "failed": failures,
        "failed_count": len(failures),
        "total_count": len(created) + len(failures),
        "a1_ignored_count": a1_ignored_count,
    }, f"已新增 {len(created)} 个临时商品" + (f"，{len(failures)} 行未导入" if failures else ""))


def _approve_conversion_request(item, user, note=""):
    conversion_request = TempProductConversionRequest.objects.select_for_update().filter(
        temp_product=item,
        status="pending",
    ).order_by("-revision").first()
    if conversion_request is None:
        raise ApiError(
            "未找到待审核的转正申请，请重新提交",
            409,
            "CONVERSION_REQUEST_NOT_FOUND",
        )
    try:
        archive_response, idempotency_key = submit_conversion_to_product_archive(
            conversion_request,
        )
    except ProductArchivePromotionError as exc:
        raise ApiError(
            f"产品档案建档失败：{exc}",
            exc.status,
            exc.code,
        ) from exc

    archive_product = archive_response["product"]
    archive_product_id = int(archive_product["id"])
    now = timezone.now()
    synced_product = Product.objects.filter(
        product_archive_id=archive_product_id,
        is_deleted=False,
    ).first()
    item.converted = True
    item.converted_product = synced_product
    item.converted_product_archive_id = archive_product_id
    item.conversion_status = "converted"
    item.conversion_review_note = str(note or "")
    item.conversion_reviewed_by = user
    item.conversion_reviewed_at = now
    item.save()

    conversion_request.status = "approved"
    conversion_request.reviewer_user_id = user.auth_user_id if user else ""
    conversion_request.reviewer_name = user.name if user else ""
    conversion_request.reviewer_actor_user_id = conversion_request.reviewer_user_id
    conversion_request.reviewer_actor_name = conversion_request.reviewer_name
    conversion_request.review_note = str(note or "")
    conversion_request.archive_product_id = archive_product_id
    conversion_request.archive_product = archive_product
    conversion_request.caller_service = "maijie-mall-backend"
    conversion_request.caller_app_id = "maijie-mall"
    conversion_request.callback_request_id = str(archive_response.get("requestId") or "")[:64]
    conversion_request.idempotency_key = idempotency_key
    conversion_request.decision_payload = {
        "decision": "approved",
        "reviewer": {
            "userId": conversion_request.reviewer_user_id,
            "name": conversion_request.reviewer_name,
        },
        "note": conversion_request.review_note,
        "archiveProduct": archive_product,
        "source": "mall-review",
    }
    conversion_request.decided_at = now
    conversion_request.save()
    return archive_product


def _close_legacy_conversion_request(item, status, user, note=""):
    conversion_request = TempProductConversionRequest.objects.filter(
        temp_product=item,
        status="pending",
    ).order_by("-revision").first()
    if conversion_request is None:
        return
    conversion_request.status = status
    conversion_request.reviewer_user_id = user.auth_user_id if user else ""
    conversion_request.reviewer_name = user.name if user else ""
    conversion_request.review_note = str(note or "")
    conversion_request.decision_payload = {
        "decision": status,
        "reviewer": {
            "userId": conversion_request.reviewer_user_id,
            "name": conversion_request.reviewer_name,
        },
        "note": conversion_request.review_note,
        "source": "legacy-mall-review",
    }
    conversion_request.decided_at = timezone.now()
    conversion_request.save()


@api_view
def temp_products(request, product_id=None, action=None):
    user = current_user(request)
    codes = set(permission_codes(user))
    can_review = user.can_use_system_admin or "temp_product.review" in codes
    can_access_all = can_access_all_temp_products(user, codes)
    if action in {"conversion-approve", "conversion-reject", "convert-to-product"} and not can_review:
        raise ApiError("无权限审核商品转正", 403, "FORBIDDEN")
    query = TempProduct.objects.select_related(
        "created_by", "conversion_requested_by", "conversion_reviewed_by",
        "target_category", "target_category__parent", "target_category__parent__parent", "target_category__parent__parent__parent",
    )
    requested_scope = str(request.GET.get("scope") or "").strip().lower()
    mine_requested = requested_scope == "mine" or request.GET.get("mine") in {"1", "true", "True"}
    if not can_access_all or mine_requested:
        query = query.filter(created_by=user)
    if request.method == "GET":
        if product_id:
            item = query.filter(pk=product_id).first()
            if not item:
                raise ApiError("临时产品不存在或无权访问", 404, "NOT_FOUND")
            return ok(temp_product_out(item))
        paginated = "page" in request.GET or "page_size" in request.GET
        raw_ids = request.GET.get("ids", "").strip()
        if raw_ids:
            try:
                ids = {int(value) for value in raw_ids.split(",") if value.strip()}
            except ValueError as exc:
                raise ApiError("临时产品编号格式无效", 422, "VALIDATION_ERROR") from exc
            query = query.filter(id__in=ids)

        category_filter_requested = any(
            request.GET.get(parameter, "").strip() not in {"", "all"}
            for parameter in ("category1", "category2", "category3", "category4")
        )
        category_path_by_id = {}
        category_facets = {}
        if paginated or category_filter_requested:
            category_ids = set(
                query.exclude(target_category_id=None)
                .values_list("target_category_id", flat=True)
                .distinct()
            )
            category_rows = Category.objects.select_related("parent", "parent__parent", "parent__parent__parent").filter(
                id__in=category_ids,
            )
            category_path_by_id = {
                category.id: category_path(category)
                for category in category_rows
            }
            for category in category_rows:
                path = tuple(category_path_by_id[category.id])
                if not path:
                    continue
                order = tuple(category_order_path(category))
                current = category_facets.get(path)
                if current is None or order < current:
                    category_facets[path] = order

        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            query = filter_queryset_search(
                query,
                keyword,
                (
                    "name", "full_name", "sku", "brand", "model", "category", "product_type",
                    "target_category__name", "target_category__parent__name",
                    "target_category__parent__parent__name", "target_category__parent__parent__parent__name",
                ),
            )
        conversion_status = request.GET.get("conversion_status", "").strip()
        if conversion_status == "converted":
            query = query.filter(Q(converted=True) | Q(conversion_status="converted"))
        elif conversion_status in {"temp", "pending", "rejected"}:
            query = query.filter(converted=False, conversion_status=conversion_status)
        elif conversion_status:
            query = query.filter(conversion_status=conversion_status)

        for level, parameter in enumerate(("category1", "category2", "category3", "category4")):
            selected = request.GET.get(parameter, "").strip()
            if not selected or selected == "all":
                continue
            matching_ids = [
                category_id
                for category_id, path in category_path_by_id.items()
                if len(path) > level and path[level] == selected
            ]
            if selected == "__uncategorized__":
                missing_category = Q(target_category__isnull=True)
                if level == 2:
                    missing_category &= Q(category="")
                shallow_category_ids = [
                    category_id
                    for category_id, path in category_path_by_id.items()
                    if len(path) <= level
                ]
                if shallow_category_ids:
                    missing_category |= Q(target_category_id__in=shallow_category_ids)
                query = query.filter(missing_category)
            elif matching_ids:
                query = query.filter(target_category_id__in=matching_ids)
            else:
                query = query.none()

        query = query.order_by("converted", "-created_at", "-id")
        if paginated:
            try:
                page = max(int(request.GET.get("page", 1)), 1)
                page_size = min(max(int(request.GET.get("page_size", 20)), 1), 100)
            except (TypeError, ValueError) as exc:
                raise ApiError("分页参数格式无效", 422, "VALIDATION_ERROR") from exc
            total = query.count()
            items = list(query[(page - 1) * page_size:page * page_size])
        else:
            items = list(query)
        optional_product_map = temp_product_optional_product_map(items)
        serialized_items = [
            temp_product_out(item, optional_product_map=optional_product_map)
            for item in items
        ]
        if not paginated:
            return ok(serialized_items)
        ordered_category_paths = [
            list(path)
            for path, _order in sorted(
                category_facets.items(),
                key=lambda item: (item[1], item[0]),
            )
        ]
        return ok({
            "items": serialized_items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "category_paths": ordered_category_paths,
        })
    payload = body(request)
    if request.method == "POST" and not product_id:
        require_permission(request, "temp_product.edit")
        from .solution_a1_prices import check_temp_a1
        check_temp_a1(user, payload)
        item = TempProduct(created_by=user)
        _apply_temp(item, payload)
        with transaction.atomic():
            item.save()
            if item.cost_price is not None:
                audit(request, object_type="temp_product", object_id=item.pk, action="update_a1",
                      before={"cost_price": None}, after={"cost_price": str(item.cost_price)}, summary="新增临时产品 A1 核价")
        return ok(temp_product_out(item), "临时产品已创建", 201)
    item = query.filter(pk=product_id).first()
    if not item:
        raise ApiError("临时产品不存在或无权访问", 404, "NOT_FOUND")
    if request.method == "PUT" and not action:
        require_permission(request, "temp_product.edit")
        from .solution_a1_prices import check_temp_a1
        with transaction.atomic():
            item = TempProduct.objects.select_for_update().get(pk=item.pk)
            check_temp_a1(user, payload, item)
            if item.converted or item.conversion_status == "converted":
                raise ApiError("已转正商品不能继续编辑", 409, "CONVERTED_PRODUCT_IMMUTABLE")
            if item.conversion_status == "pending":
                raise ApiError("商品正在审核中，不能修改", 409, "PENDING_PRODUCT_IMMUTABLE")
            previous_cost = item.cost_price
            _apply_temp(item, payload)
            item.save()
            if previous_cost != item.cost_price:
                audit(request, object_type="temp_product", object_id=item.pk, action="update_a1",
                      before={"cost_price": str(previous_cost) if previous_cost is not None else None},
                      after={"cost_price": str(item.cost_price) if item.cost_price is not None else None}, summary="修改临时产品 A1 核价")
        return ok(temp_product_out(item), "临时产品已更新")
    if action == "conversion-request" and request.method == "POST":
        with transaction.atomic():
            # Lock only the TempProduct row. PostgreSQL rejects a plain
            # FOR UPDATE over the nullable outer joins generated by
            # select_related(); the related rows are read consistently after
            # the owning row is locked.
            item = TempProduct.objects.select_for_update(of=("self",)).select_related(
                "target_category", "target_category__parent", "target_category__parent__parent", "target_category__parent__parent__parent",
                "target_mall_catalog", "target_mall_catalog__parent", "target_mall_catalog__parent__parent",
            ).get(pk=item.pk)
            if item.converted:
                raise ApiError("该临时产品已转为正式商品", 409, "ALREADY_CONVERTED")
            if item.conversion_status == "pending":
                raise ApiError("该临时产品已在审核中", 409, "ALREADY_PENDING")
            _require_temp_review_fields(item)
            item.conversion_status = "pending"
            item.conversion_note = str(payload.get("note") or "")
            item.conversion_requested_by = user
            item.conversion_requested_at = timezone.now()
            item.conversion_review_note = ""
            item.conversion_reviewed_by = None
            item.conversion_reviewed_at = None
            item.save()
            create_conversion_request(item, user, item.conversion_note)
            sync_conversion_request_to_task(item)
        return ok(temp_product_out(item), "转正申请已提交")
    if action in {"conversion-approve", "convert-to-product"} and request.method == "POST":
        require_permission(request, "temp_product.review")
        with transaction.atomic():
            item = TempProduct.objects.select_for_update().get(pk=item.pk)
            if item.converted:
                raise ApiError("该临时产品已转为正式商品", 409, "ALREADY_CONVERTED")
            if item.conversion_status != "pending":
                raise ApiError("该申请已被其他人处理，请刷新后查看", 409, "INVALID_CONVERSION_STATUS")
            _require_temp_review_fields(item)
            review_note = str(payload.get("note") or "").strip()
            archive_product = _approve_conversion_request(item, user, review_note)
            close_conversion_task(item, "approve", user)
        return ok(
            {"product": archive_product, "temp_product": temp_product_out(item)},
            "临时产品已转正并录入产品档案",
            201,
        )
    if action == "conversion-reject" and request.method == "POST":
        require_permission(request, "temp_product.review")
        review_note = str(payload.get("note") or "").strip()
        if not review_note:
            raise ApiError("请填写驳回原因", 422, "REVIEW_NOTE_REQUIRED")
        with transaction.atomic():
            item = TempProduct.objects.select_for_update().get(pk=item.pk)
            if item.converted or item.conversion_status != "pending":
                raise ApiError("该申请已被其他人处理，请刷新后查看", 409, "INVALID_CONVERSION_STATUS")
            item.conversion_status = "rejected"
            item.conversion_review_note = review_note
            item.conversion_reviewed_by = user
            item.conversion_reviewed_at = timezone.now()
            item.save()
            _close_legacy_conversion_request(item, "rejected", user, review_note)
            close_conversion_task(item, "reject", user)
        return ok(temp_product_out(item), "转正申请已驳回")
    if request.method == "DELETE":
        if item.converted or item.conversion_status == "converted":
            raise ApiError("已转正商品不能删除", 409, "CONVERTED_PRODUCT_IMMUTABLE")
        if item.conversion_status == "pending":
            raise ApiError("商品正在审核中，不能删除", 409, "PENDING_PRODUCT_IMMUTABLE")
        with transaction.atomic():
            Task.objects.filter(
                task_type="temp_product_conversion",
                reference_type="temp_product",
                reference_id=item.id,
            ).delete()
            item.delete()
        return ok(None, "临时产品已删除")
    raise ApiError("请求方法不受支持", 405)
