from __future__ import annotations

from datetime import date
from io import BytesIO
import re
import unicodedata

import pymupdf
from PIL import Image, ImageOps, UnidentifiedImageError

from .other_invoice_tax import AIR, ROAD_WATER, BRIDGE_TOLL, VAT_TYPES, RATES, normalize_other_tax
from .rail_invoice_tax import RAIL_PAPER, normalize_tax_meta
from .air_invoice_amounts import parse_air_amounts
from .invoice_ocr_engine import InvoiceOcrEngineError, recognize_image_text
from .invoice_travel_dates import DATE_PATTERN, parse_travel_date
from .invoice_buyer_extraction import buyer_name_from_text
from .invoice_ofd_renderer import OfdRenderError, render_ofd_pages


OCR_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf", ".ofd"}
MAX_IMAGE_PIXELS = 40_000_000
MAX_RENDER_DIMENSION = 3200
MAX_PDF_PAGES = 3
ISSUE_DATE_LABEL = r"(?:(?:开\s*票|填\s*开|开\s*具)\s*日\s*期|invoice\s*date)"


class InvoiceOcrError(ValueError):
    pass


def _normalized_text(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.replace("\x00", "").replace("丨", "|")
    # Preserve table columns and line boundaries; only repair split decimals.
    text = re.sub(r"(?<=\d)[ \t]+(?=[.,])", "", text)
    text = re.sub(r"(?<=[.,])[ \t]+(?=\d)", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff])[ \t]+(?=[\u4e00-\u9fff])", "", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _number(value: str) -> float | None:
    try:
        return round(float(str(value).replace(",", "")), 2)
    except (TypeError, ValueError):
        return None


def _match_amount(text: str, patterns: list[str]) -> float | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            value = _number(match.group(1))
            if value is not None:
                return value
    return None


def _invoice_number(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    labels = r"(?:电\s*子\s*)?(?:发\s*票|客\s*票)\s*号(?:\s*码)?|票\s*据\s*号\s*码|invoice\s*(?:no\.?|number)|\bNo\.?(?=[\s:：|0-9])"
    for label in re.finditer(labels, text, re.IGNORECASE):
        tail = text[label.end():].lstrip(" :：|\t\r\n")
        match = re.match(r"[0-9A-Z]+(?:[ \t]+[0-9]+)*", tail, re.IGNORECASE)
        if not match:
            continue
        pieces = match.group().split()
        value = "".join(pieces).upper()
        remainder = tail[match.end():]
        if label.group().lower().rstrip(".") == "no" and (not value.isdigit() or len(value) != 8):
            continue
        # Never take a prefix of a longer number, decimal amount or date.
        if remainder.startswith((".", ",", "-", "/")):
            continue
        if value.isdigit() and len(value) not in {8, 20} and remainder.startswith(("\n", "\r")):
            # Some PDF text layers put one printed number on two lines. Stop
            # at a complete 8/20-digit number rather than consuming the next ID.
            following = re.match(r"\r?\n[ \t]*([0-9]+(?:[ \t]+[0-9]+)*)(?=\r?\n|$)", remainder)
            if following:
                joined = value + re.sub(r"\s+", "", following.group(1))
                if len(joined) in {8, 20}:
                    return joined
        if len(pieces) > 1:
            # An 8-digit invoice number next to a 12-digit invoice code is
            # ambiguous without coordinates; do not manufacture a 20-digit ID.
            if value.isdigit() and len(value) in {8, 20} and [len(piece) for piece in pieces] not in ([8, 12], [12, 8]):
                return value
        elif 8 <= len(value) <= 24:
            return value
    if _is_rail_ticket(text):
        match = re.search(r"(?:^|\n)([0-9A-Z]{9,10})(?=\s|$)", text, re.IGNORECASE)
        if match:
            return match.group(1).upper()
    return ""


def _invoice_date(text: str) -> str:
    # OCR boxes can split a printed date into "20 26年02 月03 日". Repair
    # spacing only inside this labelled date, without joining invoice numbers.
    date_pattern = DATE_PATTERN
    issue_label = ISSUE_DATE_LABEL
    labels = [issue_label, r"(?<!\w)日\s*期"]
    for label in labels:
        for match in re.finditer(rf"{label}[：:\s|]*{date_pattern}", text, re.IGNORECASE):
            try:
                return date(*(int(re.sub(r"\s+", "", value)) for value in match.groups())).isoformat()
            except ValueError:
                continue
        # An unreadable issue date must not be replaced with a service/travel date.
        if label == issue_label and re.search(issue_label, text, re.IGNORECASE):
            return ""
    return ""


def _travel_date(text: str) -> str:
    return parse_travel_date(text)


def _is_ride_itinerary(text: str) -> bool:
    return bool(re.search(r"行程单", text) and re.search(r"打车|网约车|快车|出租车", text)
                and not re.search(r"航空运输电子客票|航班", text))


def _clean_text_field(value: str) -> str:
    cleaned = re.split(r"(?:\||密码区|纳税人识别号|统一社会信用代码|税号|销售方|地址|电话|开户行|账号)", value, maxsplit=1)[0]
    return cleaned.strip(" :：|,，;；")[:255]


def _buyer_name(text: str) -> str:
    return buyer_name_from_text(text)


def _item_summary(text: str) -> str:
    patterns = [
        r"(?:项目名称|商品名称|服务名称)[：:]\s*([^\n]{2,100})",
        r"货物或应税劳务、服务名称[：:]\s*([^\n]{2,100})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip(" :：|,，;；")[:255]
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not re.search(r"项目名称|商品名称|服务名称|货物或应税劳务", line):
            continue
        for candidate in lines[index + 1:index + 4]:
            if re.search(r"金额|税率|税额|合计", candidate):
                continue
            value = re.split(r"[￥¥]|\s+\d", candidate, maxsplit=1)[0].strip(" :：|,，;；")
            if len(value) >= 2:
                return value[:255]
    return ""


def _is_rail_ticket(text: str) -> bool:
    if re.search(r"增值税|专用发票|普通发票", text):
        return False
    return bool(re.search(r"铁路电子客票|火车票|限乘当日当次车|检票[:：]", text))


def _invoice_type(text: str) -> str:
    # OCR may split a title across lines or columns. Compact only the title
    # evidence; keep the original layout for numbers, parties and amounts.
    title_text = re.sub(r"[\s|]+", "", text)
    special = bool(re.search(r"专用发票|第三联[:：]?发票联|第二联[:：]?抵扣联", title_text))
    ordinary = "普通发票" in title_text
    if special and ordinary:
        return "其他票据"
    if special:
        return "增值税专用发票"
    if re.search(r"通行费", text) and re.search(r"电子.*发票", text):
        return "通行费电子普通发票"
    if re.search(r"(?:桥|闸).*通行费.*发票|(?:桥|闸).*通行费票据", text) and not re.search(r"财政|收据|电子", text):
        return BRIDGE_TOLL
    if ordinary:
        return "增值税电子普通发票"
    if _is_rail_ticket(text):
        if re.search(r"退票(?:手续费|费)", text):
            return "铁路电子客票（退票费）"
        return "铁路电子客票" if re.search(r"电子发票|铁路电子客票", text) else RAIL_PAPER
    if _is_ride_itinerary(text):
        return "其他票据"
    if re.search(r"航空运输电子客票|行程单|航班", text):
        return "航空运输电子客票"
    # "电子发票" describes the medium, not whether it is 普通 or 专用.
    # Leave ambiguous titles unresolved so the image header retry can run.
    if re.search(r"公路客票|道路客运|长途汽车|汽车票|客运班车|水路客票|轮船票|船票", text) and not re.search(r"订单|预约|非报销|行程信息", text):
        return ROAD_WATER
    return "其他票据"


def _other_tax_evidence(text, invoice_type):
    if invoice_type not in VAT_TYPES | {AIR, ROAD_WATER, BRIDGE_TOLL}:
        return None
    value = {"invoiceType": invoice_type}
    if re.search(r"税率|征收率", text):
        rates = set(re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*%", text))
        rates = {format(float(rate), "g") for rate in rates}
        exempt, non_taxable = "免税" in text, "不征税" in text
        if len(rates) > 1 or (rates and (exempt or non_taxable)):
            value.update(rate="mixed", rateSource="printed")
        elif len(rates) == 1 and next(iter(rates)) in RATES:
            value.update(rate=rates.pop(), rateSource="printed")
        elif exempt or non_taxable:
            value.update(rate="non_taxable" if non_taxable else "exempt", rateSource="printed")
    if invoice_type == ROAD_WATER:
        value["namedPassengerConfirmed"] = bool(re.search(r"(?<![0-9A-Z])\d{6}[0-9*]{8}\d{3}[0-9X](?![0-9A-Z])", text, re.I))
    if invoice_type == BRIDGE_TOLL:
        value["bridgeTollConfirmed"] = not bool(re.search(r"财政|收据|非报销|订单|预约", text))
    if invoice_type == AIR:
        value["airElectronicConfirmed"] = bool(re.search(r"电子发票.*航空运输", text) and re.fullmatch(r"\d{20}", _invoice_number(text)))
    return normalize_other_tax(value)


def _category(text: str, item_summary: str) -> str:
    source = f"{text}\n{item_summary}"
    if _is_rail_ticket(text):
        return "高铁票" if re.search(r"(?<![0-9A-Z])[GDC]\s*\d{1,4}(?![0-9A-Z])|高铁|动车", text, re.IGNORECASE) else "火车"
    if _is_ride_itinerary(text):
        return "交通费"
    source = item_summary or re.sub(r"密码区[^\n]*|纳税人识别号[^\n]*", "", source)
    if re.search(r"航空|机票|航班|行程单", source):
        return "飞机"
    if re.search(r"道路客运|长途汽车|汽车票|客运班车", source):
        return "长途汽车"
    if re.search(r"住宿|酒店|宾馆|客房", source):
        return "住宿费"
    if re.search(r"餐饮|餐费|食品|饭店|餐厅", source):
        return "餐费"
    if re.search(r"招待|宴请", source):
        return "业务招待费"
    if re.search(r"办公用品|文具|打印|耗材", source):
        return "办公费"
    if re.search(r"通信|通讯|电话费|话费|宽带|网络服务", source):
        return "通讯费"
    if re.search(r"出租车|网约车|地铁|公交|运输服务", source):
        return "交通费"
    return "其他"


def _air_international_marker(text: str) -> bool:
    # Airport, carrier and agency names do not establish the journey's scope.
    # Keep explicit international/overseas markers even beside those names;
    # domestic business use still requires the applicant's confirmation.
    compact = re.sub(r"\s+", "", text)
    journey_text = re.sub(r"国际机场|中国国际航空|国际旅行社", "", compact)
    journey_text = re.sub(r"(?:国内[/、或]?国际|国际[/、或]?国内)(?:标识|标志|类型)?[:：]?国内", "", journey_text)
    return bool(re.search(r"国际|境外", journey_text))


def parse_invoice_text(raw_text: str) -> dict:
    text = _normalized_text(raw_text)
    invoice_no = _invoice_number(text)
    invoice_date = _invoice_date(text)
    invoice_type = _invoice_type(text)
    rail_refund = invoice_type == "铁路电子客票（退票费）"
    air_ticket = invoice_type == "航空运输电子客票"
    # A refund-fee invoice reimburses the charge, not the original fare or the
    # money returned to the passenger. Its printed amount often has no 元 suffix.
    invoice_amount = _match_amount(text, [
        r"退票(?:手续费|费)[：:\s￥¥]*(-?[0-9][0-9,]*(?:\.\d{1,2})?)(?![\d.])",
    ] if rail_refund else [
        r"价税合计[^\n]{0,80}?(?:小写[)）]?\s*)?[￥¥]\s*(-?[0-9][0-9,]*\.\d{1,2})(?!\d)",
        r"(?:发票金额|总金额|价税合计)[：:\s￥¥]*(-?[0-9][0-9,]*\.\d{1,2})(?!\d)",
        r"票价[：:\s￥¥]*(-?[0-9][0-9,]*\.\d{1,2})(?!\d)",
    ])
    if invoice_amount is None and _is_ride_itinerary(text):
        invoice_amount = _match_amount(text, [r"合计[：:\s￥¥]*(-?[0-9][0-9,]*\.\d{1,2})\s*元"])
    amount_without_tax = _match_amount(text, [
        r"(?:不含税金额|合计\s*金额)[：:\s￥¥]*(-?[0-9][0-9,]*\.\d{2})(?!\d)",
    ])
    tax_amount = _match_amount(text, [
        r"(?:合计[^\n]{0,40}?)?税额[：:\s￥¥]*(-?[0-9][0-9,]*\.\d{2})(?!\d)",
    ])
    subtotal = re.search(r"(?:^|\n)合计[^\n]*?[￥¥]\s*(-?[\d,]+\.\d{2})[^\n]*?[￥¥]\s*(-?[\d,]+\.\d{2})", text)
    if subtotal:
        if amount_without_tax is None:
            amount_without_tax = _number(subtotal.group(1))
        if tax_amount is None:
            tax_amount = _number(subtotal.group(2))
    tax_meta = normalize_tax_meta({
        "travelDate": _travel_date(text),
        "taxSource": "printed" if tax_amount is not None else "",
        "netSource": "printed" if amount_without_tax is not None else "",
    })
    other_evidence = _other_tax_evidence(text, invoice_type)
    if other_evidence is not None:
        tax_meta["otherTax"] = other_evidence
        tax_meta["formulaBlocked"] = bool(re.search(r"红字|负数|退票|退款|作废|非报销|订单|预约|USD|EUR|HKD|JPY|[$€£]", text, re.I)) or any(value is not None and value < 0 for value in (invoice_amount, tax_amount, amount_without_tax))
    if invoice_type == RAIL_PAPER:
        # Keep only the confirmation boolean, never the passenger identifier.
        identity = bool(re.search(r"(?<![0-9A-Z])\d{6}[0-9*]{8}\d{3}[0-9X](?![0-9A-Z])", text, re.I))
        tax_meta["formulaBlocked"] = bool(re.search(r"税额|红字|负数|退票|退款|行程信息提示|非报销|订单|预约", text)) or any(value is not None and value < 0 for value in (invoice_amount, tax_amount, amount_without_tax))
        tax_meta["railPaperConfirmed"] = identity and not tax_meta["formulaBlocked"]
    elif invoice_type == "铁路电子客票":
        rates = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[%％]", text)
        tax_meta["formulaBlocked"] = (bool(re.search(r"红字|负数|退票|退款|免税|不征税|行程信息提示|非报销|订单|预约", text))
            or any(float(rate) != 9 for rate in rates)
            or any(value is not None and value < 0 for value in (invoice_amount, tax_amount, amount_without_tax)))
    if invoice_amount is None and _is_rail_ticket(text) and not rail_refund:
        invoice_amount = _match_amount(text, [r"[￥¥]\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*元"])
    if air_ticket:
        invoice_amount, amount_without_tax, tax_amount, air_warnings = parse_air_amounts(text, evidence=other_evidence)
        tax_meta["taxSource"] = "printed" if tax_amount is not None else ""
        tax_meta["netSource"] = "derived" if amount_without_tax is not None else ""
        tax_meta["otherTax"] = normalize_other_tax(other_evidence)
        if air_warnings or _air_international_marker(text):
            tax_meta["formulaBlocked"] = True
    if invoice_amount is None and not rail_refund and not air_ticket and amount_without_tax is not None and tax_amount is not None:
        invoice_amount = round(amount_without_tax + tax_amount, 2)
    if amount_without_tax is None and invoice_amount is not None and tax_amount is not None:
        amount_without_tax = round(invoice_amount - tax_amount, 2)
        tax_meta["netSource"] = "derived"
    if tax_amount is None and not air_ticket and invoice_amount is not None and amount_without_tax is not None:
        tax_amount = round(invoice_amount - amount_without_tax, 2)
        tax_meta["taxSource"] = "derived"

    buyer_name = _buyer_name(text)
    item_summary = "铁路退票费" if rail_refund else _item_summary(text)
    warnings = air_warnings if air_ticket else []
    if all(value is not None for value in (invoice_amount, amount_without_tax, tax_amount)) and abs(invoice_amount - amount_without_tax - tax_amount) > .05:
        warnings.append("票面未税金额与税额之和不等于价税合计，已停止自动填写金额，请人工核对")
        invoice_amount = None
        tax_meta["formulaBlocked"] = True
    fields = {
        "invoiceNo": invoice_no,
        "invoiceDate": invoice_date,
        "invoiceAmount": invoice_amount,
        "amountWithoutTax": amount_without_tax,
        "taxAmount": tax_amount,
        "buyerName": buyer_name,
        "itemSummary": item_summary,
        "invoiceType": invoice_type,
        "category": _category(text, item_summary),
        "invoiceTaxMeta": tax_meta,
    }
    required = [("invoiceNo", "发票号码"), ("invoiceDate", "开票日期"), ("invoiceAmount", "发票金额")]
    vat_layout = invoice_type in {"增值税专用发票", "增值税电子普通发票", "通行费电子普通发票"} or ("纳税人识别号" in text and "价税合计" in text)
    if vat_layout:
        required.append(("buyerName", "购买方名称"))
    if invoice_type == "增值税专用发票":
        required += [("amountWithoutTax", "发票不含税金额"), ("taxAmount", "发票税额")]
    if air_ticket and re.search(r"增值税额|税额", text):
        required.append(("taxAmount", "发票税额"))
    missing = [label for key, label in required if fields[key] in {"", None}]
    useful_keys = ("invoiceNo", "invoiceDate", "invoiceAmount", "taxAmount", "buyerName", "itemSummary")
    useful_count = sum(fields[key] not in {"", None} for key in useful_keys)
    status = "recognized" if not missing else "partial" if useful_count else "failed"
    if missing:
        warnings.append(f"请核对并补充：{'、'.join(missing)}")
    if invoice_type == "其他票据" and useful_count:
        status = "partial"
        warnings.append("未能确认票种，请对照原始票据选择正确票种")
    if any(value is not None and value < 0 for value in (invoice_amount, amount_without_tax, tax_amount)):
        status = "partial"
        warnings.append("识别到红字或负数发票，不能自动作为正数报销金额，请联系财务核对")
    return {
        "status": status,
        "confidence": round(useful_count / len(useful_keys) * 100),
        "confidenceKind": "field_completeness",
        "fields": fields,
        "missingFields": missing,
        "warnings": warnings,
    }


def _prepare_image(image: Image.Image) -> Image.Image:
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise InvoiceOcrError("图片像素过大，请压缩后重试")
    image = ImageOps.exif_transpose(image).convert("RGB")
    if max(image.size) > MAX_RENDER_DIMENSION:
        image.thumbnail((MAX_RENDER_DIMENSION, MAX_RENDER_DIMENSION), Image.Resampling.LANCZOS)
    return image


def _invoice_header_type(text: str) -> str:
    text = re.sub(r"[\s|]+", "", _normalized_text(text))
    if not re.search(r"电子发|增值税", text):
        return ""
    kinds = set(re.findall(r"[（(]\s*(?:增值税)?(普通|专用)发票\s*[）)]", text))
    kinds.update(re.findall(r"增值税(?:电子)?(普通|专用)发票", text))
    if len(kinds) != 1:
        return ""
    return "电子发票（普通发票）" if kinds.pop() == "普通" else "电子发票（增值税专用发票）"


def _supplement_invoice_type(image: Image.Image, text: str) -> str:
    normalized = _normalized_text(text)
    if (_invoice_type(normalized) != "其他票据" or not _invoice_number(normalized)
            or not re.search(ISSUE_DATE_LABEL, normalized) or "价税合计" not in normalized):
        return text
    # Red seals can cover the dark-red invoice title. Read only the upper
    # centre again, using the red channel to separate dark lettering from ink.
    width, height = image.size
    header = image.crop((int(width * .2), 0, int(width * .8), max(1, int(height * .22))))
    scale = min(3, MAX_RENDER_DIMENSION / max(header.size))
    header = header.resize((max(1, round(header.width * scale)), max(1, round(header.height * scale))), Image.Resampling.LANCZOS)
    red = header.getchannel("R")
    for prepared in [red.point(lambda value: 255 if value > 160 else 0), ImageOps.autocontrast(red)]:
        try:
            title = _invoice_header_type(recognize_image_text(prepared.convert("RGB")))
        except InvoiceOcrEngineError:
            continue
        if title:
            # Only the explicit title is accepted; cropped numbers, dates and
            # amounts never replace the first pass's full-page fields.
            return f"票种：{title}\n{text}"
    return text


def _supplement_invoice_buyer(image: Image.Image, text: str) -> str:
    normalized = _normalized_text(text)
    company_invoice = _invoice_type(normalized) in {"增值税专用发票", "增值税电子普通发票", "通行费电子普通发票"}
    if _buyer_name(normalized) or not (company_invoice or re.search(r"购买方|购货单位|购货方|购方", normalized)):
        return text
    # The party block is above the item table in ordinary VAT layouts. Keep its
    # full width so the buyer/seller boundary survives the second OCR pass.
    width, height = image.size
    region = image.crop((0, 0, width, max(1, round(height * .6))))
    scale = min(2, MAX_RENDER_DIMENSION / max(region.size))
    region = region.resize((max(1, round(region.width * scale)), max(1, round(region.height * scale))), Image.Resampling.LANCZOS)
    prepared = ImageOps.autocontrast(region.getchannel("R")).convert("RGB")
    try:
        buyer = _buyer_name(recognize_image_text(prepared))
    except InvoiceOcrEngineError:
        return text
    # Only supplement this missing field; preserve the original totals/dates.
    return f"购买方名称：{buyer}\n{text}" if buyer else text


def _ocr_image(image: Image.Image) -> str:
    try:
        prepared = _prepare_image(image)
        text = _supplement_invoice_type(prepared, recognize_image_text(prepared))
        return _supplement_invoice_buyer(prepared, text)
    except InvoiceOcrEngineError as exc:
        raise InvoiceOcrError(str(exc)) from exc


def _image_text(data: bytes) -> str:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise InvoiceOcrError("图片像素过大，请压缩后重试")
            image.load()
            return _ocr_image(image)
    except InvoiceOcrError:
        raise
    except (UnidentifiedImageError, OSError) as exc:
        raise InvoiceOcrError("无法读取票据图片") from exc


def _document_text(pages) -> str:
    texts = list(pages)
    numbers = {_invoice_number(_normalized_text(text)) for text in texts}
    numbers.discard("")
    if len(numbers) > 1:
        raise InvoiceOcrError("文件包含多张不同发票，请拆分后分别上传识别")
    return "\n".join(texts)


def _pdf_text(data: bytes) -> str:
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.is_encrypted or document.page_count < 1:
                raise InvoiceOcrError("PDF 已加密或没有可识别页面")
            if document.page_count > MAX_PDF_PAGES:
                raise InvoiceOcrError("票据最多支持 3 页，请拆分后分别上传识别")
            # Always read the visible page through the same OCR as uploaded images.
            # A PDF's hidden/embedded text must never supply or override a field.
            return _document_text(_pdf_page_ocr(page) for page in document)
    except InvoiceOcrError:
        raise
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise InvoiceOcrError("无法读取 PDF 票据") from exc


def _pdf_page_ocr(page) -> str:
    longest = max(page.rect.width, page.rect.height, 1)
    zoom = min(2.5, MAX_RENDER_DIMENSION / longest)
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    with Image.open(BytesIO(pixmap.tobytes("png"))) as image:
        return _ocr_image(image)


def _ofd_text(data: bytes) -> str:
    try:
        with render_ofd_pages(data, max_pages=MAX_PDF_PAGES, max_dimension=MAX_RENDER_DIMENSION) as pages:
            return _document_text(_image_text(page.read_bytes()) for page in pages)
    except OfdRenderError as exc:
        raise InvoiceOcrError(str(exc)) from exc


def recognize_invoice_file(upload, extension: str) -> dict:
    data = upload.read()
    upload.seek(0)
    if extension in {".jpg", ".jpeg", ".png"}:
        text = _image_text(data)
    elif extension == ".pdf":
        text = _pdf_text(data)
    elif extension == ".ofd":
        text = _ofd_text(data)
    else:
        raise InvoiceOcrError("该文件格式不支持票据识别")
    return parse_invoice_text(text)
