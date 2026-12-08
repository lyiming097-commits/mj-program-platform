import json
from decimal import Decimal, InvalidOperation, ROUND_UP

from .api_utils import ApiError
from .models import Product


EMPTY_PACKAGE_SIZE = {
    "length": "",
    "width": "",
    "height": "",
    "volumeM3": "",
}
MAX_MEASUREMENT = Decimal("999999999999")
MEASUREMENT_QUANTUM = Decimal("0.000001")
MAX_OPTIONAL_PRODUCTS = 200

# Keep this list in sync with the lifecycle choices exposed by Product
# Archive.  A temporary product may leave the field empty while it is a
# draft, but a conversion request must use one of these canonical values.
PRODUCT_LIFECYCLE_OPTIONS = (
    "待开发",
    "新产品",
    "成熟产品",
    "拟淘汰",
    "淘汰产品",
)


def _measurement(value, label):
    if value is None or isinstance(value, bool):
        raw = ""
    else:
        raw = str(value).strip()
    if not raw:
        return None
    try:
        number = Decimal(raw)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ApiError(f"{label}必须是有效数字", 422, "INVALID_TEMP_PRODUCT_MEASUREMENT") from exc
    if not number.is_finite():
        raise ApiError(f"{label}必须是有效数字", 422, "INVALID_TEMP_PRODUCT_MEASUREMENT")
    if number < 0:
        raise ApiError(f"{label}不能小于0", 422, "INVALID_TEMP_PRODUCT_MEASUREMENT")
    if number > MAX_MEASUREMENT:
        raise ApiError(
            f"{label}不能超过{format(MAX_MEASUREMENT, 'f')}",
            422,
            "INVALID_TEMP_PRODUCT_MEASUREMENT",
        )
    if number.as_tuple().exponent < -6:
        raise ApiError(f"{label}最多保留6位小数", 422, "INVALID_TEMP_PRODUCT_MEASUREMENT")
    return number.quantize(MEASUREMENT_QUANTUM).normalize()


def _decimal_text(number):
    if number is None:
        return ""
    result = format(number, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def measurement_text(value):
    return _decimal_text(_measurement(value, "数值"))


def _json_value(value, label):
    if not isinstance(value, str):
        return value
    raw = value.strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ApiError(f"{label}格式无效", 422, "INVALID_TEMP_PRODUCT_FIELD") from exc


def normalize_package_size(value):
    source = _json_value(value, "包装尺寸")
    if source in (None, ""):
        return dict(EMPTY_PACKAGE_SIZE)
    if not isinstance(source, dict):
        raise ApiError("包装尺寸必须是对象", 422, "INVALID_TEMP_PRODUCT_FIELD")

    dimensions = {}
    for key, label in (
        ("length", "包装长度"),
        ("width", "包装宽度"),
        ("height", "包装高度"),
    ):
        number = _measurement(source.get(key), label)
        dimensions[key] = _decimal_text(number)

    volume = ""
    if all(dimensions.values()):
        volume_value = (
            Decimal(dimensions["length"])
            * Decimal(dimensions["width"])
            * Decimal(dimensions["height"])
            / Decimal("1000000")
        ).quantize(Decimal("0.01"), rounding=ROUND_UP)
        volume = _decimal_text(volume_value)
    return {**dimensions, "volumeM3": volume}


def normalize_gross_weight(value):
    return _measurement(value, "产品毛重")


def normalize_optional_product_archive_ids(value, *, validate=True):
    source = _json_value(value, "选配件")
    if source in (None, ""):
        source = []
    if not isinstance(source, list):
        raise ApiError("选配件产品档案 ID 必须是数组", 422, "INVALID_OPTIONAL_PRODUCT_ARCHIVE_IDS")

    result = []
    seen = set()
    for raw_value in source:
        if isinstance(raw_value, bool):
            product_archive_id = None
        else:
            try:
                product_archive_id = int(str(raw_value).strip())
            except (TypeError, ValueError):
                product_archive_id = None
        if product_archive_id is None or product_archive_id <= 0:
            raise ApiError(
                "选配件产品档案 ID 必须是正整数",
                422,
                "INVALID_OPTIONAL_PRODUCT_ARCHIVE_IDS",
            )
        if product_archive_id in seen:
            continue
        seen.add(product_archive_id)
        result.append(product_archive_id)

    if len(result) > MAX_OPTIONAL_PRODUCTS:
        raise ApiError(
            f"选配件最多选择{MAX_OPTIONAL_PRODUCTS}个产品",
            422,
            "TOO_MANY_OPTIONAL_PRODUCTS",
        )
    if not validate or not result:
        return result

    valid_ids = set(Product.objects.filter(
        product_archive_id__in=result,
        product_archive_id__gt=0,
        is_deleted=False,
    ).values_list("product_archive_id", flat=True))
    missing_ids = [value for value in result if value not in valid_ids]
    if missing_ids:
        rendered = "、".join(str(value) for value in missing_ids[:5])
        raise ApiError(
            f"选配件未同步或已删除：{rendered}",
            422,
            "OPTIONAL_PRODUCT_ARCHIVE_IDS_NOT_FOUND",
        )
    return result
