"""Annual assessment drafts and confirmed calculation rules."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
from pathlib import PurePath
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
import re

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import Employee
from .business_settings import business_setting_response, check_business_settings_access, read_business_setting
from .permissions import CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER, get_crm_permission_user_ids


DEFAULT = {"draft": None, "active": None}
MAX_SOURCE_TEXT_LENGTH = 60_000


def _decimal(value, label, *, optional=False):
    if optional and value in (None, ""):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}须为有效数值") from None
    if not number.is_finite() or abs(number) > 10**12 or number.as_tuple().exponent < -6:
        raise ValueError(f"{label}超出可计算范围")
    return number


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("请填写有效考核日期")
    return date.fromisoformat(value)


def _draft(value, year):
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("草稿格式错误")
    start, end = _date(value.get("start")), _date(value.get("end"))
    if start > end or start.year not in (year - 1, year) or end.year != year or (end - start).days > 366:
        raise ValueError("考核起止日期需在选定考核年度范围内，总长不超过一年")
    title, source_name, text = value.get("title", ""), value.get("sourceName", ""), value.get("sourceText", "")
    if any(not isinstance(item, str) or len(item) > limit for item, limit in ((title, 160), (source_name, 255), (text, 60000))):
        raise ValueError("考核标题、文件名或制度正文过长")
    rules = value.get("rules", [])
    if not isinstance(rules, list) or len(rules) > 100:
        raise ValueError("每个年度最多 100 条规则")
    items, seen_ids, all_people = [], set(), set()
    for item in rules:
        if not isinstance(item, dict) or item.get("type") not in ("fixed", "percent", "unit"):
            raise ValueError("请选择有效的奖金公式")
        id_, name, metric, quote = (item.get(key, "") for key in ("id", "name", "metric", "sourceQuote"))
        if not isinstance(id_, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", id_) or id_ in seen_ids:
            raise ValueError("规则标识无效或重复")
        if any(not isinstance(part, str) or len(part) > limit for part, limit in ((name, 120), (metric, 120), (quote, 2400))):
            raise ValueError("规则名称、基数和制度条款超出长度")
        people = item.get("userIds", [])
        if not isinstance(people, list) or len(people) > 500 or any(not isinstance(uid, str) or not uid or len(uid) > 64 for uid in people):
            raise ValueError("请选择有效人员")
        all_people.update(people)
        seen_ids.add(id_)
        numbers = {key: _decimal(item.get(key), label, optional=True) for key, label in (
            ("value", "金额或比例"), ("divisor", "除数"), ("coefficient", "系数"),
            ("minimum", "保底"), ("cap", "封顶"), ("threshold", "起奖基数"))}
        if numbers["divisor"] is not None and numbers["divisor"] <= 0:
            raise ValueError("除数必须大于零")
        if numbers["minimum"] is not None and numbers["cap"] is not None and numbers["minimum"] > numbers["cap"]:
            raise ValueError("保底不能大于封顶")
        items.append({"id": id_, "name": name.strip(), "metric": metric.strip(), "sourceQuote": quote.strip(),
                      "type": item["type"], "reviewed": item.get("reviewed") is True, "userIds": list(dict.fromkeys(people)),
                      **{key: str(number) if number is not None else None for key, number in numbers.items()}})
    if all_people and all_people - {row["user_id"] for row in _people()}:
        raise ValueError("适用人员包含不可用的 CRM 账号，请重新选择")
    return {"title": title.strip(), "start": start.isoformat(), "end": end.isoformat(), "sourceName": source_name.strip(),
            "sourceText": text.strip(), "rules": items}


def _prepare(value, current):
    active = current.get("active")
    draft = value["draft"]
    if value["activate"]:
        if not draft or not draft["title"] or not draft["rules"] or any(
            not rule["name"] or not rule["reviewed"] or not rule["userIds"] or
            any(rule[key] is None for key in ("value", "divisor", "coefficient")) or
            ((rule["type"] != "fixed" or rule["threshold"] is not None) and not rule["metric"]) for rule in draft["rules"]
        ):
            raise ValueError("确认前请填写考核名称、公式和适用人员，并核对全部条款")
        active, draft = draft, None
    return {"draft": draft, "active": active}


def _year(request):
    year = int(request.GET.get("year", "0"))
    if not 2000 <= year <= 2099:
        raise ValueError("请选择考核年度")
    return year


def _people():
    ids = get_crm_permission_user_ids(CRM_PERMISSION_USER) | get_crm_permission_user_ids(CRM_PERMISSION_ADMIN)
    return list(Employee.objects.filter(pk__in=ids, status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED)
                .order_by("name", "pk").values("user_id", "name"))


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def assessment_settings(request):
    denied = check_business_settings_access(request)
    if denied is not None:
        return denied
    try:
        year = _year(request)
    except ValueError:
        return JsonResponse({"error": "请选择有效考核年度"}, status=400)
    return business_setting_response(request, f"assessment:{year}", lambda value: {
        "draft": _draft(value.get("draft"), year), "activate": value.get("activate") is True,
    }, DEFAULT, prepare=_prepare, extras={"people": _people()} if request.method == "GET" else None)


def _pdf_text(raw):
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(BytesIO(raw))
        if reader.is_encrypted:
            raise ValueError("请先解除 PDF 文件密码后再导入")
        if len(reader.pages) > 100:
            raise ValueError("PDF 文件超过 100 页")
        parts = []
        length = 0
        for page in reader.pages:
            part = page.extract_text().strip()
            if part:
                length += len(part) + bool(parts)
                if length > MAX_SOURCE_TEXT_LENGTH:
                    raise ValueError("制度正文超过 60,000 字")
                parts.append(part)
    except (PyPdfError, RecursionError) as exc:
        raise ValueError("PDF 文件读取失败，请检查文件是否完整") from exc
    if not parts:
        raise ValueError("PDF 未提取到文字，请导入含文本的文件")
    return "\n".join(parts)


@csrf_exempt
@require_http_methods(["POST"])
def assessment_import(request):
    denied = check_business_settings_access(request)
    if denied is not None:
        return denied
    uploaded = request.FILES.get("file")
    if uploaded is None or uploaded.size > 5 * 1024 * 1024:
        return JsonResponse({"error": "请选择 5 MB 以下的制度文件"}, status=400)
    extension = PurePath(uploaded.name).suffix.lower()
    try:
        raw = uploaded.read()
        if extension in (".txt", ".csv", ".md"):
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("gb18030")
        elif extension == ".pdf":
            text = _pdf_text(raw)
        elif extension in (".docx", ".xlsx"):
            with ZipFile(BytesIO(raw)) as archive:
                entries = archive.infolist()
                if len(entries) > 500 or sum(info.file_size for info in entries) > 12 * 1024 * 1024:
                    raise ValueError("文件展开后超过可处理大小")
                if extension == ".docx":
                    root = ElementTree.fromstring(archive.read("word/document.xml"))
                    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                    text = "\n".join("".join(node.text or "" for node in paragraph.iter(ns + "t")) for paragraph in root.iter(ns + "p"))
                else:
                    from openpyxl import load_workbook

                    lines = []
                    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
                    try:
                        for sheet in workbook.worksheets[:20]:
                            lines.append(sheet.title)
                            for row in sheet.iter_rows(max_row=min(sheet.max_row or 1000, 1000), max_col=min(sheet.max_column or 40, 40), values_only=True):
                                line = "\t".join(str(cell) if cell is not None else "" for cell in row).rstrip()
                                if line:
                                    lines.append(line)
                                if len(lines) > 6000:
                                    raise ValueError("制度表格记录过多")
                        text = "\n".join(lines)
                    finally:
                        workbook.close()
        else:
            raise ValueError("可导入 PDF、DOCX、XLSX、TXT、CSV 或 Markdown 文件")
        if not text.strip() or len(text) > MAX_SOURCE_TEXT_LENGTH:
            raise ValueError("未提取到制度文字，或正文超过 60,000 字")
        return JsonResponse({"name": PurePath(uploaded.name).name, "text": text.strip()})
    except (BadZipFile, ElementTree.ParseError, KeyError, OSError, ValueError, RuntimeError) as exc:
        return JsonResponse({"error": str(exc) if isinstance(exc, ValueError) else "制度文件读取失败"}, status=400)


@csrf_exempt
@require_http_methods(["POST"])
def assessment_calculation(request):
    from . import views

    denied = check_business_settings_access(request)
    if denied is not None:
        return denied
    try:
        year = _year(request)
        data = views._body(request)
        active = read_business_setting(f"assessment:{year}", DEFAULT)["active"]
        user_id, input_values = data.get("userId"), data.get("inputs")
        if not active or not isinstance(user_id, str) or not isinstance(input_values, dict) or len(input_values) > 100:
            raise ValueError("请先确认本年度规则并选择适用人员")
        eligible = [rule for rule in active["rules"] if user_id in rule["userIds"]]
        if not eligible:
            raise ValueError("所选人员无适用规则")
        rows, total, pending = [], Decimal(0), False
        for rule in eligible:
            value, divisor, coefficient = (Decimal(rule[key]) for key in ("value", "divisor", "coefficient"))
            base = _decimal(input_values.get(rule["id"]), rule["metric"], optional=True)
            amount = None
            if rule["type"] == "fixed" and (rule["threshold"] is None or base is not None):
                amount = value / divisor * coefficient
            elif base is not None:
                amount = value * base / divisor * coefficient
                if rule["type"] == "percent":
                    amount /= 100
            if amount is not None:
                if rule["minimum"] is not None:
                    amount = max(amount, Decimal(rule["minimum"]))
                if rule["cap"] is not None:
                    amount = min(amount, Decimal(rule["cap"]))
                if rule["threshold"] is not None and base is not None and base < Decimal(rule["threshold"]):
                    amount = Decimal(0)
                if abs(amount) > 10**15:
                    raise ValueError("计算结果超出可处理的金额范围")
                amount = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                total += amount
            else:
                pending = True
            rows.append({"name": rule["name"], "amount": str(amount) if amount is not None else None})
        return JsonResponse({"rows": rows, "knownTotal": str(total), "total": None if pending else str(total)})
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
