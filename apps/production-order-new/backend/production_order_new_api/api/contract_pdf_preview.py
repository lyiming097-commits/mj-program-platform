from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.core import signing
from django.http import FileResponse, JsonResponse

from ..models import SalesOrderRecord
from ..services.money import format_chinese_amount, manual_contract_amount
from ..services.settings import normalize_contract_template_snapshot
from .sales_records import (
    _can_edit_order,
    _details as _persisted_order_details,
)


logger = logging.getLogger(__name__)

CONTRACT_PDF_PREVIEW_SIGNING_SALT = "production-order-new.contract-pdf-preview.v1"
CONTRACT_PDF_PREVIEW_MAX_AGE = 10 * 60
STANDARD_CONTRACT_TYPE_ALIASES = {
    "标准合同（改）": "标准合同",
    "标准微调合同": "标准合同",
}
CONTRACT_PDF_RESOURCE_PATTERNS = (
    re.compile(r"^contracts/[^/]+/pdf-preview$"),
    re.compile(r"^contract-pdf-previews/[^/]+$"),
)


def build_contract_pdf(payload: dict, seller: dict) -> bytes:
    # Keep ReportLab optional for management commands that never render PDFs.
    from ..services.contract_pdf import build_contract_pdf as render_contract_pdf

    return render_contract_pdf(payload, seller)


def is_local_contract_pdf_resource(resource: str) -> bool:
    return any(pattern.fullmatch(resource) for pattern in CONTRACT_PDF_RESOURCE_PATTERNS)


def _error(message: str, *, status: int, code: str) -> JsonResponse:
    return JsonResponse({"ok": False, "error": message, "code": code}, status=status)


def _request_user_id(request) -> str:
    return str(
        getattr(request, "auth_user_id", "")
        or getattr(request, "auth_actor_user_id", "")
        or ""
    ).strip()


def _body(request) -> dict:
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("请求 JSON 格式错误") from exc
    if not isinstance(payload, dict):
        raise ValueError("请求体必须是 JSON 对象")
    return payload


def _find_order(public_id: str) -> SalesOrderRecord | None:
    try:
        order_id = uuid.UUID(str(public_id))
    except (TypeError, ValueError, AttributeError):
        return None
    return SalesOrderRecord.objects.filter(id=order_id, deleted_at__isnull=True).first()


def _money(value) -> Decimal:
    try:
        amount = Decimal(str(value if value not in (None, "") else 0).replace(",", "").strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("合同金额格式不正确") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("合同金额格式不正确")
    return amount


def _date_text(value) -> str:
    return value.isoformat() if value else ""


def _draft_details(data: dict, order: SalesOrderRecord) -> dict:
    stored = _persisted_order_details(order)
    details = data.get("contractDetails", stored)
    if not isinstance(details, dict):
        raise ValueError("合同明细格式不正确")
    details = dict(details)
    if "contractAmountOverride" not in details and "contractAmountOverride" in stored:
        details["contractAmountOverride"] = stored["contractAmountOverride"]
    if order.contract_register_mode:
        details.pop("contractAmountOverride", None)
    trusted_template_snapshot = normalize_contract_template_snapshot(
        stored.get("templateSnapshot")
    )
    if trusted_template_snapshot:
        details["templateSnapshot"] = trusted_template_snapshot
    else:
        details.pop("templateSnapshot", None)
    if "contractNo" in data:
        contract_no = data.get("contractNo")
    elif "contractNo" in details:
        contract_no = details.get("contractNo")
    else:
        contract_no = order.order_no
    details["contractNo"] = str(contract_no or "")
    details["buyerName"] = str(data.get("buyerName") or details.get("buyerName") or order.buyer_name or order.customer_name or "")

    product_lines = data.get("productLines", details.get("productLines"))
    if product_lines is None:
        product_lines = [{
            "id": line.crm_product_line_id or str(line.id),
            "productId": line.crm_product_id or "",
            "kingdeeCode": line.kingdee_code or "",
            "productName": line.product_name or "",
            "specModel": line.specification or "",
            "brandModel": line.brand_model or "",
            "unit": line.unit or "",
            "quantity": float(line.quantity or 0),
            "salePrice": float(line.unit_price or 0),
            "taxRate": float(line.tax_rate or 0),
            "remark": line.other_note or "",
        } for line in order.lines.all()]
    if product_lines is not None and not isinstance(product_lines, list):
        raise ValueError("合同产品明细格式不正确")
    if isinstance(product_lines, list):
        normalized_lines = []
        for row in product_lines:
            if not isinstance(row, dict):
                raise ValueError("合同产品明细格式不正确")
            normalized = dict(row)
            if "salePrice" not in normalized:
                normalized["salePrice"] = normalized.get("unitPrice", normalized.get("price", 0))
            normalized_lines.append(normalized)
        details["productLines"] = normalized_lines
    return details


def _draft_contract_amount(details: dict) -> Decimal:
    total = Decimal("0")
    rows = details.get("productLines") if isinstance(details.get("productLines"), list) else []
    for index, row in enumerate(rows, start=1):
        quantity = _money(row.get("quantity"))
        unit_price = _money(row.get("salePrice", row.get("unitPrice", row.get("price"))))
        line_amount = (quantity * unit_price).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
        if line_amount < 0:
            raise ValueError(f"第{index}条产品金额格式不正确")
        total += line_amount
    override = manual_contract_amount(details)
    return override if override is not None else total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _seller_profile(data: dict, details: dict, order: SalesOrderRecord, signing_company: str) -> dict:
    stored = (
        dict(order.crm_company_entity_snapshot)
        if isinstance(order.crm_company_entity_snapshot, dict)
        else {}
    )
    seller = {
        "companyName": str(
            stored.get("fullName")
            or stored.get("companyName")
            or stored.get("name")
            or signing_company
            or ""
        ).strip(),
        "taxNumber": str(stored.get("taxNumber") or stored.get("tax_number") or "").strip(),
        "bankName": str(stored.get("bankName") or stored.get("bank_name") or "").strip(),
        "bankAccount": str(stored.get("bankAccount") or stored.get("bank_account") or "").strip(),
        "address": str(stored.get("address") or "").strip(),
        "phone": str(stored.get("phone") or "").strip(),
    }
    draft_business = details.get("sellerBusinessInfo")
    if not isinstance(draft_business, dict):
        draft_business = data.get("companyBusinessInfo")
    if isinstance(draft_business, dict) and any(str(value or "").strip() for value in draft_business.values()):
        seller = {
            "companyName": str(
                draft_business.get("fullName")
                or draft_business.get("companyName")
                or signing_company
                or seller["companyName"]
            ).strip(),
            "taxNumber": str(draft_business.get("taxNumber") or "").strip(),
            "bankName": str(draft_business.get("bankName") or "").strip(),
            "bankAccount": str(draft_business.get("bankAccount") or "").strip(),
            "address": str(draft_business.get("address") or "").strip(),
            "phone": str(draft_business.get("phone") or "").strip(),
        }
    return seller


def _preview_root() -> Path:
    configured = getattr(settings, "CONTRACT_PDF_PREVIEW_ROOT", None)
    if configured:
        return Path(configured)
    finance_root = Path(getattr(settings, "FINANCE_ATTACHMENT_ROOT", settings.BASE_DIR / "finance_attachments"))
    return finance_root / "contract-pdf-previews"


def _cleanup_stale_previews(root: Path) -> None:
    cutoff = time.time() - CONTRACT_PDF_PREVIEW_MAX_AGE
    for stale_path in root.glob("*.pdf"):
        try:
            if stale_path.stat().st_mtime < cutoff:
                stale_path.unlink(missing_ok=True)
        except OSError:
            continue


def _create_preview(request, contract_id: str):
    order = _find_order(contract_id)
    if order is None:
        return _error("订单不存在或当前账号无权查看", status=404, code="ORDER_NOT_FOUND")
    try:
        data = _body(request)
        if order.locked_at or not _can_edit_order(request, order):
            # Read-only viewers may preview the saved contract, but browser
            # supplied products, parties and clauses must not become an
            # official-looking downloadable document.
            data = {}
        raw_contract_type = str(data.get("contractType", order.contract_type) or "").strip()
        contract_type = STANDARD_CONTRACT_TYPE_ALIASES.get(raw_contract_type, raw_contract_type)
        if contract_type != "标准合同":
            return _error(
                "只有标准合同可以预览或导出",
                status=400,
                code="CONTRACT_PDF_TYPE_UNSUPPORTED",
            )
        details = _draft_details(data, order)
        auxiliary_expenses = data.get("auxiliaryExpenses", order.auxiliary_expenses)
        if not isinstance(auxiliary_expenses, list):
            raise ValueError("辅助费用信息格式不正确")
        contract_amount = _draft_contract_amount(details)
        details["amountUppercase"] = format_chinese_amount(contract_amount)
    except ValueError as exc:
        return _error(str(exc), status=400, code="CONTRACT_PDF_INVALID_DRAFT")

    signing_company = str(
        data.get("sellerName", data.get("signingCompany", order.seller_name))
        or ""
    ).strip()
    seller = _seller_profile(data, details, order, signing_company)
    opportunity = order.crm_opportunity_snapshot if isinstance(order.crm_opportunity_snapshot, dict) else {}
    payload = {
        "name": str(data.get("name", data.get("projectName", order.project_name)) or "").strip(),
        "customerName": str(data.get("customerName", order.customer_name) or "").strip(),
        "dealerCustomerName": str(
            data.get("dealerCustomerName", opportunity.get("dealerCustomerName")) or ""
        ).strip(),
        "ourAmount": contract_amount,
        "contractSigningDate": str(
            data.get("contractSigningDate", data.get("signingDate", _date_text(order.signing_date))) or ""
        ).strip(),
        "contractType": contract_type,
        "signingCompany": signing_company,
        "sellerName": signing_company,
        "auxiliaryExpenses": auxiliary_expenses,
        "contractDetails": details,
    }
    try:
        pdf_content = build_contract_pdf(payload, seller)
    except Exception:
        logger.exception("Local sales order contract PDF generation failed")
        return _error("合同PDF生成失败", status=500, code="CONTRACT_PDF_GENERATION_FAILED")

    filename_stem = str(details.get("contractNo") or order.order_no or order.project_name or "销售合同").strip()
    filename_stem = re.sub(r"[\r\n/\\]+", "-", filename_stem).strip()[:120] or "销售合同"
    filename = f"{filename_stem}-合同预览.pdf"
    preview_id = uuid.uuid4().hex
    preview_root = _preview_root()
    preview_path = preview_root / f"{preview_id}.pdf"
    temporary_path = preview_root / f".{preview_id}.tmp"
    try:
        preview_root.mkdir(parents=True, exist_ok=True)
        _cleanup_stale_previews(preview_root)
        temporary_path.write_bytes(pdf_content)
        os.replace(temporary_path, preview_path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        return _error(
            "合同PDF预览文件生成失败",
            status=500,
            code="CONTRACT_PDF_STORAGE_FAILED",
        )

    token = signing.dumps(
        {
            "previewId": preview_id,
            "userId": _request_user_id(request),
            "filename": filename,
        },
        salt=CONTRACT_PDF_PREVIEW_SIGNING_SALT,
        compress=True,
    )
    response = JsonResponse({
        "previewUrl": (
            "/api/production-order-new/crm-parity/contract-pdf-previews/"
            f"{quote(token, safe='')}"
        ),
        "filename": filename,
        "expiresIn": CONTRACT_PDF_PREVIEW_MAX_AGE,
    })
    response["Cache-Control"] = "no-store"
    return response


def _serve_preview(request, preview_token: str):
    try:
        payload = signing.loads(
            str(preview_token or "").strip(),
            salt=CONTRACT_PDF_PREVIEW_SIGNING_SALT,
            max_age=CONTRACT_PDF_PREVIEW_MAX_AGE,
        )
    except (signing.BadSignature, signing.SignatureExpired):
        return _error(
            "合同PDF预览已失效，请重新生成",
            status=403,
            code="CONTRACT_PDF_PREVIEW_EXPIRED",
        )
    if not isinstance(payload, dict):
        return _error("合同PDF预览链接无效", status=403, code="CONTRACT_PDF_PREVIEW_INVALID")

    preview_id = str(payload.get("previewId") or "").strip()
    signed_user_id = str(payload.get("userId") or "").strip()
    current_user_id = _request_user_id(request)
    if not re.fullmatch(r"[0-9a-f]{32}", preview_id) or not current_user_id or signed_user_id != current_user_id:
        return _error("无权访问该合同PDF预览", status=403, code="CONTRACT_PDF_PREVIEW_FORBIDDEN")

    preview_path = _preview_root() / f"{preview_id}.pdf"
    if not preview_path.is_file():
        return _error(
            "合同PDF预览已失效，请重新生成",
            status=404,
            code="CONTRACT_PDF_PREVIEW_NOT_FOUND",
        )
    filename = str(payload.get("filename") or "销售合同预览.pdf").replace("\r", "").replace("\n", "")
    disposition = "attachment" if str(request.GET.get("download") or "").strip() == "1" else "inline"
    response = FileResponse(preview_path.open("rb"), content_type="application/pdf")
    response["Content-Disposition"] = (
        f"{disposition}; filename=contract-preview.pdf; filename*=UTF-8''{quote(filename)}"
    )
    response["Cache-Control"] = "private, no-store, no-transform"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def handle_local_contract_pdf_resource(request, resource: str):
    parts = resource.split("/")
    if len(parts) == 3 and parts[0] == "contracts" and parts[2] == "pdf-preview":
        return _create_preview(request, parts[1])
    if len(parts) == 2 and parts[0] == "contract-pdf-previews":
        return _serve_preview(request, parts[1])
    return None
