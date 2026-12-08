"""Claim-scoped expense grouping; does not alter amounts or workflow."""
import re

MATTER_GROUP_COLORS = {"blue", "teal", "violet", "amber", "rose", "slate"}


def normalize_matter_groups(value):
    if not isinstance(value, list) or len(value) > 50:
        raise ValueError("事项分组必须是数组，最多 50 组")
    groups, ids, names = [], set(), set()
    for raw in value:
        if not isinstance(raw, dict):
            raise ValueError("事项分组格式不正确")
        group_id, name, color = raw.get("id"), raw.get("name"), raw.get("color")
        if not isinstance(group_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", group_id) or group_id in {"all", "unassigned"}:
            raise ValueError("事项分组标识不正确")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 40:
            raise ValueError("事项名称请填写 1 至 40 个字符")
        if group_id in ids or name.strip().casefold() in names:
            raise ValueError("事项分组标识或名称重复")
        if not isinstance(color, str) or color not in MATTER_GROUP_COLORS:
            raise ValueError("事项分组颜色不正确")
        ids.add(group_id)
        names.add(name.strip().casefold())
        groups.append({"id": group_id, "name": name.strip(), "color": color})
    return groups
