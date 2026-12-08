"""Normalize external locations without promoting unreadable text to a city."""
from .region_directory import get_snapshot, resolve_source_city, resolve_source_province


def procurement_region_values(province, city="", district="", *, title="", purchaser="", snapshot=None):
    snapshot = snapshot or get_snapshot()
    raw = {"province": str(province or "").strip(), "city": str(city or "").strip(), "district": str(district or "").strip()}
    province_ref = resolve_source_province(raw["province"], snapshot=snapshot)
    city_ref = resolve_source_city(raw["city"], province_ref["code"], snapshot=snapshot) if province_ref else None
    district_ref = snapshot.resolve(raw["district"], "district", city_ref["code"]) if city_ref else None
    refs = {"province": province_ref, "city": city_ref, "district": district_ref}
    unresolved = [level for level in raw if raw[level] and not refs[level]]
    return {
        "province_name": refs["province"]["name"] if refs["province"] else "",
        "city_name": refs["city"]["name"] if refs["city"] else "",
        "district": refs["district"]["name"] if refs["district"] else "",
        **{f"{level}_code": refs[level]["code"] if refs[level] else "" for level in raw},
        "region_revision": snapshot.revision,
        "region_resolution": {"status": "pending" if unresolved else "matched", "basis": "platform_directory",
                              "unresolved": unresolved},
    }


def source_item_regions(item):
    snapshot = get_snapshot()
    if "provinceCode" in item:
        # Historical replay inputs use these structured columns as the authority.
        return procurement_region_values(
            item.get("provinceCode"), item.get("cityCode"), item.get("districtCode"), snapshot=snapshot
        )
    province_code = snapshot.resolve(item.get("provinceCode"), "province")
    province = province_code["code"] if province_code else item.get("provinceName")
    province_ref = resolve_source_province(province, snapshot=snapshot)
    city_code = snapshot.resolve(item.get("cityCode"), "city", province_ref["code"]) if province_ref else None
    city = city_code["code"] if city_code else item.get("cityName")
    city_ref = resolve_source_city(city, province_ref["code"], snapshot=snapshot) if province_ref else None
    district_value = item.get("districtCode") or item.get("districtName") or item.get("district", "")
    district_code = snapshot.resolve(district_value, "district", city_ref["code"]) if city_ref else None
    district = district_code["code"] if district_code else district_value
    return procurement_region_values(province, city, district, snapshot=snapshot)
