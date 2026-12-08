"""Field-weighted customer completeness; kept in parity with the editable desktop form."""
import math

EMPTY = {"-", "—", "未填写", "未评级", "无评级", "未了解"}
PRODUCT_NAMES = ["讲台", "互联板", "中控", "平台", "录播", "扩声", "家具", "线缆", "其他"]
PRODUCT_ALIASES = {"平台": "校园管理平台", "录播": "录播主机", "扩声": "扩声系统"}
RATING_KEYS = ["localStatus", "businessFit", "officeScale", "annualRevenue", "techCapability",
               "deliveryCapability", "userRelations", "cooperationProductRating"]
STRENGTH_KEYS = ["headcount", "orgCompleteness", "officeEnvironment", "buildingQuality", "registeredCapital",
                 "atmosphere", "businessCapability", "leadingSalesperson", "productDecisionMaker",
                 "purchaseDecisionMaker", "bossInfluence", "orgNotes", "strengthNotes"]


def has_information(value):
    if isinstance(value, list):
        return any(has_information(item) for item in value)
    if isinstance(value, (bool, int, float)):
        return math.isfinite(value)
    return isinstance(value, str) and bool(value.strip()) and value.strip() not in EMPTY


def mapping(value):
    return value if isinstance(value, dict) else {}


def records(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, (list, tuple)) else []


def positive(value):
    try:
        return float(value) > 0
    except (ValueError, TypeError):
        return False


def completeness(customer, contacts=(), portrait=None, profile=None):
    portrait, profile = mapping(portrait), mapping(profile)
    registry = mapping(customer.get("registryProfile"))
    basic = [registry.get("source"), customer.get("name"), registry.get("creditNo"),
        customer.get("categoryLevel1") or customer.get("categoryLevel1Id"),
        "" if customer.get("categoryLevel2") == "未分类" else customer.get("categoryLevel2") or customer.get("categoryLevel2Id"),
        *([customer.get("countryCode")] if customer.get("addressScope") == "overseas"
          else [customer.get("province"), customer.get("city")]), customer.get("address")]
    filled = sum(map(has_information, basic))
    total = len(basic) + 12 + 12
    filled += min(12, sum(has_information(value) for row in records(contacts) for value in
        [row.get("name"), [row.get("phone"), row.get("wechat")], row.get("position"), row.get("remark")]))
    filled += min(12, sum(has_information(value) for row in records(portrait.get("dealerUserRelations")) for value in [
        row.get("userName") or row.get("userCustomerId"), row.get("relationshipStrength"), row.get("relationshipType"),
        row.get("currentCustomerContact") or row.get("maintainer") or row.get("currentCustomerContactId") or row.get("maintainerContactId"),
        row.get("relatedCustomerContact") or row.get("relatedCustomerContactId"), row.get("relationshipNote") or row.get("note")]))
    products = records(portrait.get("cooperationProducts"))
    for name in PRODUCT_NAMES:
        product = next((row for row in products if str(row.get("name") or "").strip() == name), None)
        if product is None:
            product = next((row for row in products if str(row.get("name") or "").strip() == PRODUCT_ALIASES.get(name, name)), {})
        filled += sum(map(has_information, [product.get("status") if product.get("status") in ("can", "cannot") else "",
            str(product.get("localCompetitor") or ""), str(product.get("reason") or "")]))
        total += 3
    if customer.get("categoryLevel1") in {"经销商", "大客户"}:
        scope, strength, scores = mapping(profile.get("scope")), mapping(profile.get("strength")), mapping(portrait.get("ratingScores"))
        reasons = mapping(scores.get("reasons"))
        level = profile.get("level") or 0
        values = [level if positive(level) else "", portrait.get("salesRating"), scope.get("coverage"),
            scope.get("areas"), scope.get("focus"), profile.get("summary")]
        values += [strength.get(key) for key in STRENGTH_KEYS]
        values += [value for key in RATING_KEYS for value in [scores.get(key), reasons.get(key)]]
        for row in records(portrait.get("customDimensions")):
            fields = [row.get("name"), row.get("rating") if row.get("rating") in ("高", "中", "低") else "", row.get("value")]
            if any(map(has_information, fields)):
                values += fields
        if has_information(portrait.get("ratingReason")):
            values.append(portrait["ratingReason"])
        filled += sum(map(has_information, values))
        total += len(values)
    return {"filled": filled, "total": total, "percent": math.floor(filled * 100 / total + .5) if total else 0}
