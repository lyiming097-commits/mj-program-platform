"""Attendance configuration, separate from work logs and abnormal records."""
from datetime import date
import uuid

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from crm_api.models import (
    CrmAttendanceConfigurationVersion as Version,
    CrmAttendanceGroupTemplate as Group,
    CrmAttendanceGroupSetting as Setting,
    CrmAttendanceGroupMonthSetting as Month,
    CrmAttendanceRosterMember as Member,
)

BASE_MONTH = date(2000, 1, 1)


def month_start():
    return timezone.localdate().replace(day=1)


def next_month(value):
    return date(value.year + (value.month == 12), value.month % 12 + 1, 1)


def parse_month(value):
    try:
        parsed = date.fromisoformat(str(value) + "-01")
        if not 2000 <= parsed.year <= 2100:
            raise ValueError()
        return parsed
    except (ValueError, TypeError):
        raise ValueError("请选择有效月份")


def person_key(department_id, employee_id):
    return f"{department_id}:{employee_id}"


def group_config(group):
    return {"attendanceGroupId": str(group.pk), "name": group.name,
            "attendanceTime": group.attendance_time, "nonAttendanceTime": group.non_attendance_time,
            "requiredVisitCount": group.required_visit_count, "attendanceEnabled": True}


def setting_config(setting, default_id):
    if setting is None:
        return {"attendanceGroupId": str(default_id or "")}
    return {"attendanceGroupId": str(setting.attendance_group_id or ""),
            "attendanceTime": setting.attendance_time, "nonAttendanceTime": setting.non_attendance_time,
            "requiredVisitCount": setting.required_visit_count, "attendanceEnabled": setting.attendance_enabled}


class RuleBook:
    """One read per collection; shared by the UI and attendance calculation."""
    def __init__(self, month):
        from . import views
        self.month = month
        self.groups = {str(g.pk): g for g in Group.objects.all()}
        default = next((g for g in self.groups.values() if g.is_default), None)
        self.default_id = str(default.pk) if default else ""
        self.default = group_config(default) if default else {
            "attendanceGroupId": "", "attendanceTime": views.DEFAULT_CRM_ATTENDANCE_TIME,
            "nonAttendanceTime": "", "requiredVisitCount": 0, "attendanceEnabled": True,
        }
        self.versions = {}
        self.future = {}
        for row in Version.objects.order_by("effective_month", "id"):
            key = (row.kind, row.subject_key)
            if row.effective_month <= month:
                self.versions[key] = row.configuration
            else:
                self.future.setdefault(key, row)

    def group(self, group_id):
        group_id = str(group_id or "")
        return self.versions.get(("group", group_id)) or (
            group_config(self.groups[group_id]) if group_id in self.groups else {}
        )

    def assignment(self, department_id, employee_id, setting=None):
        return self.versions.get(("person", person_key(department_id, employee_id)),
                                 setting_config(setting, self.default_id))

    def rule(self, department_id, employee_id, setting=None):
        assignment = self.assignment(department_id, employee_id, setting)
        group = self.group(assignment.get("attendanceGroupId"))
        group_row = self.groups.get(str(assignment.get("attendanceGroupId", "")))
        custom_count = assignment.get("requiredVisitCountOverride")
        has_custom = custom_count is not None and not (group_row and group_row.is_builtin)
        rule = {**(group or assignment or self.default),
                "attendanceGroupId": assignment.get("attendanceGroupId", ""),
                "attendanceGroupName": group.get("name", "原个人配置"),
                "hasPersonalVisitCount": has_custom,
                "isBuiltinGroup": bool(group_row and group_row.is_builtin),
                "excludeFromVisitStats": bool(group_row and group_row.exclude_from_visit_stats)}
        if has_custom:
            rule["requiredVisitCount"] = custom_count
        return rule


def snapshot_defaults(row, rule, actor, source="snapshot"):
    return {
        "department_name": row["department"], "employee_name": row["businessperson"],
        "attendance_time": rule.get("attendanceTime", ""),
        "non_attendance_time": rule.get("nonAttendanceTime", ""),
        "required_visit_count": rule.get("requiredVisitCount", 0),
        "attendance_enabled": rule.get("attendanceEnabled", True),
        "group_id_snapshot": rule.get("attendanceGroupId", ""),
        "group_name": rule.get("attendanceGroupName", ""),
        "rule_source": source, "updated_by": actor,
        "roster_generation": rule.get("rosterGeneration", 0),
    }


class MonthlyRules:
    """Saved month first, otherwise copy the person's effective attendance settings.

    Resolve by employee ID across department moves. A new membership generation
    prevents a returning employee inheriting old or pre-scheduled assignments.
    Reads never create monthly records, including future-month previews.
    """
    def __init__(self, month, user_ids=None):
        self.month = month
        self.book = RuleBook(month)
        self.personal = PersonalSettings(month, book=self.book)
        self.legacy_books = {month: self.book}
        self.settings = {(str(s.department_id), str(s.employee_id)): s for s in Setting.objects.all()}
        self.members = {str(m.employee_id): m for m in Member.objects.all()}
        rows = Month.objects.filter(year=month.year, month=month.month)
        if user_ids is not None:
            rows = rows.filter(employee_id__in=user_ids)
        self.rows = {}
        for row in rows.order_by("-year", "-month", "-updated_at", "-pk"):
            member = self.members.get(str(row.employee_id))
            if member and month >= member.entered_month and row.roster_generation != member.generation:
                continue
            self.rows.setdefault(str(row.employee_id), []).append(row)

    def resolve(self, department_id, user_id):
        key = (str(department_id), str(user_id))
        member = self.members.get(key[1])
        generation = member.generation if member and self.month >= member.entered_month else 0
        rows = self.rows.get(key[1], [])
        latest = rows[0] if rows else None
        if latest:
            candidates = [r for r in rows if (r.year, r.month) == (latest.year, latest.month)]
            latest = next((r for r in candidates if str(r.department_id) == key[0]), latest)
            # Old snapshots predate group_id_snapshot: resolve identity at their
            # own month while retaining their exact count and time values.
            original_month = date(latest.year, latest.month, 1)
            if not latest.group_id_snapshot and original_month not in self.legacy_books:
                self.legacy_books[original_month] = RuleBook(original_month)
            original = self.legacy_books.get(original_month, self.book)
            fallback = original.rule(*key, self.settings.get(key))
            explicit_custom = latest.group_name == "自定义"
            group_id = "" if explicit_custom else latest.group_id_snapshot or fallback.get("attendanceGroupId", "")
            group = self.book.groups.get(group_id)
            exact = (latest.year, latest.month) == (self.month.year, self.month.month)
            result = {
                "attendanceGroupId": group_id,
                "attendanceGroupName": latest.group_name or fallback.get("attendanceGroupName", ""),
                "attendanceTime": latest.attendance_time, "nonAttendanceTime": latest.non_attendance_time,
                "requiredVisitCount": latest.required_visit_count, "attendanceEnabled": latest.attendance_enabled,
                "isBuiltinGroup": bool(group and group.is_builtin), "hasPersonalVisitCount": explicit_custom,
                "excludeFromVisitStats": bool(group and group.exclude_from_visit_stats),
                "source": latest.rule_source, "configured": exact,
                "inheritedFromMonth": "", "isCustom": explicit_custom,
                "rosterGeneration": generation,
            }
            # Interpret old manually edited rows without rewriting historical data.
            if not explicit_custom and latest.rule_source in {"legacy", "manual", "personal"}:
                result = classify_configuration(result, original.group(group_id))
            return result
        rule = self.personal.resolve(*key)
        return {**rule, "source": "settings", "configured": False, "inheritedFromMonth": ""}


RULE_FIELDS = ("attendanceTime", "nonAttendanceTime", "requiredVisitCount", "attendanceEnabled")


def classify_configuration(config, template=None, *, custom=False):
    """A group is an applied template, never a live binding to its current values."""
    config = dict(config)
    source_id = str(config.get("sourceGroupId") or config.get("attendanceGroupId") or "")
    different = template and any(config.get(k, True if k == "attendanceEnabled" else "") !=
                                 template.get(k, True if k == "attendanceEnabled" else "") for k in RULE_FIELDS)
    is_custom = bool(custom or config.get("isCustom") or not config.get("attendanceGroupId") or different)
    config.update(sourceGroupId=source_id, isCustom=is_custom, hasPersonalVisitCount=is_custom)
    if is_custom:
        config.update(attendanceGroupId="", attendanceGroupName="自定义", isBuiltinGroup=False, excludeFromVisitStats=False)
    return config


class PersonalSettings:
    """Full effective-month configurations, independent of monthly records."""
    def __init__(self, month, book=None):
        self.month = month
        self.book = book or RuleBook(month)
        self.members = {str(m.employee_id): m for m in Member.objects.all()}
        self.settings = {(str(s.department_id), str(s.employee_id)): s for s in Setting.objects.all()}

    def key(self, user_id):
        member = self.members.get(str(user_id))
        generation = member.generation if member and self.month >= member.entered_month else 0
        return f"{user_id}:{generation}"

    def resolve(self, department_id, user_id):
        config = self.book.versions.get(("settings", self.key(user_id)))
        if config is None:
            # Compatibility for historical months that predate independent settings.
            config = self.book.rule(department_id, user_id, self.settings.get((str(department_id), str(user_id))))
            config = classify_configuration(config, self.book.group(config.get("attendanceGroupId")))
        member = self.members.get(str(user_id))
        generation = member.generation if member and self.month >= member.entered_month else 0
        group = self.book.groups.get(str(config.get("attendanceGroupId") or ""))
        return {**config, "rosterGeneration": generation, "configured": False,
                "isBuiltinGroup": bool(group and group.is_builtin),
                "excludeFromVisitStats": bool(group and group.exclude_from_visit_stats),
                "source": config.get("source", "default"), "inheritedFromMonth": ""}

    def save(self, user_id, config, actor):
        Version.objects.update_or_create(kind="settings", subject_key=self.key(user_id), effective_month=self.month,
            defaults={"configuration": dict(config), "changed_by": actor})


def initialize_personal_settings(people, now):
    """One-time adoption of existing settings/presets; never re-read months later.

    Monthly rows are left byte-for-byte intact. Old custom values and next-month
    presets become full configurations so rollout does not discard user input.
    """
    personal = PersonalSettings(now)
    existing_keys = set(Version.objects.filter(kind="settings").values_list("subject_key", flat=True))
    changed = 0
    for row in people:
        user_id = row["userId"]
        if personal.key(user_id) in existing_keys:
            continue
        member = personal.members.get(user_id)
        generation = member.generation if member else 0
        records = list(Month.objects.filter(employee_id=user_id, roster_generation=generation)
                       .order_by("year", "month", "updated_at", "pk"))
        prior = [r for r in records if (r.year, r.month) <= (now.year, now.month)]
        base = personal.resolve(row["departmentId"], user_id)

        def adopt(record):
            original = RuleBook(date(record.year, record.month, 1))
            group_id = record.group_id_snapshot or base.get("attendanceGroupId", "")
            template = original.group(group_id)
            config = {**base, "attendanceGroupId": group_id, "sourceGroupId": group_id,
                      "attendanceGroupName": record.group_name or template.get("name", "自定义"),
                      "attendanceTime": record.attendance_time, "nonAttendanceTime": record.non_attendance_time,
                      "requiredVisitCount": record.required_visit_count, "attendanceEnabled": record.attendance_enabled,
                      "source": record.rule_source, "isCustom": record.group_name == "自定义"}
            config = classify_configuration(config, template)
            config["source"] = "personal" if config["isCustom"] else "group"
            return config

        config = adopt(prior[-1]) if prior else base
        personal.save(user_id, config, "attendance_settings_initialization")
        for record in records:
            when = date(record.year, record.month, 1)
            if when > now:
                PersonalSettings(when).save(user_id, adopt(record), "attendance_settings_initialization")
        existing_keys.add(personal.key(user_id))
        changed += 1
    return changed


def snapshot_people():
    """Use the same enabled, active CRM organization as the management screen."""
    from . import views
    from .permissions import get_crm_enabled_department_ids
    views.ensure_crm_sales_org_departments_materialized()
    department_ids = get_crm_enabled_department_ids()
    employee_ids = views._attendance_group_employee_ids(department_ids)
    relations = views.DepartmentEmployee.objects.select_related("department", "employee").filter(
        department_id__in=department_ids, employee_id__in=employee_ids,
        employee__status=views.Employee.STATUS_ACTIVE,
        employee__account_status=views.Employee.ACCOUNT_ENABLED,
    ).order_by("employee_id", "department_id")
    rows, seen = [], set()
    for relation in relations:
        if views.crm_sales_org_is_configured() and relation.employee_id in seen:
            continue
        seen.add(relation.employee_id)
        rows.append({"departmentId": str(relation.department_id), "userId": str(relation.employee_id),
                     "department": relation.department.name, "businessperson": relation.employee.name})
    return rows


def sync_attendance_roster():
    """Observe entries/exits; initialize entrants using the current default group.

    First deployment records the current roster without changing existing rules.
    Subsequent entries, including returning staff, start a new generation.
    """
    from . import views
    people = snapshot_people()
    now = month_start()
    changed = False
    with transaction.atomic():
        revision, _ = views.CrmConfigurationRevision.objects.select_for_update().get_or_create(
            key=views.CRM_CONFIGURATION_ATTENDANCE_GROUPS, defaults={"revision": 1})
        views.CrmConfigurationRevision.objects.select_for_update().get_or_create(
            key=views.CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES, defaults={"revision": 1})
        _, bootstrap = views.CrmConfigurationRevision.objects.get_or_create(
            key="attendance-roster-initialized", defaults={"revision": 1})
        members = {str(m.employee_id): m for m in Member.objects.all()}
        active_ids = {r["userId"] for r in people}
        for member in members.values():
            if member.active and str(member.employee_id) not in active_ids:
                member.active = False
                member.save(update_fields=["active", "updated_at"])
                changed = True
        book = RuleBook(now)
        for row in people:
            member = members.get(row["userId"])
            if member and member.active:
                continue
            generation = 0 if bootstrap else (member.generation + 1 if member else 1)
            member, _ = Member.objects.update_or_create(employee_id=row["userId"], defaults={
                "active": True, "generation": generation, "entered_month": now,
            })
            members[row["userId"]] = member
            if bootstrap:
                continue
            group = book.group(book.default_id) or book.default
            config = {**group, "attendanceGroupName": group.get("name", "默认分组"), "rosterGeneration": generation,
                      "source": "default", "isCustom": False}
            PersonalSettings(now).save(row["userId"], config, "attendance_roster")
            Month.objects.update_or_create(department_id=row["departmentId"], employee_id=row["userId"],
                year=now.year, month=now.month, defaults=snapshot_defaults(row, config, "attendance_roster", "default"))
            changed = True
        changed = bool(initialize_personal_settings(people, now)) or changed
        if changed:
            views._advance_configuration_revision(revision)
            transaction.on_commit(views._invalidate_attendance_group_template_caches)
    return {"members": len(active_ids), "initialized": bootstrap, "changed": changed}


def create_month_snapshot(month=None, actor="attendance_month_snapshot"):
    """Idempotent scheduled snapshot; never overwrite an existing monthly row."""
    from . import views
    month = month or month_start()
    if month > month_start() or month.day != 1:
        raise ValueError("只能生成已开始月份的考勤快照")
    if month == month_start():
        sync_attendance_roster()
    people = snapshot_people()
    with transaction.atomic():
        revision, _ = views.CrmConfigurationRevision.objects.select_for_update().get_or_create(
            key=views.CRM_CONFIGURATION_ATTENDANCE_GROUPS, defaults={"revision": 1})
        views.CrmConfigurationRevision.objects.select_for_update().get_or_create(
            key=views.CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES, defaults={"revision": 1})
        rules = MonthlyRules(month, [r["userId"] for r in people])
        created = 0
        for row in people:
            key = (row["departmentId"], row["userId"])
            config = rules.resolve(*key)
            saved, added = Month.objects.get_or_create(
                department_id=key[0], employee_id=key[1], year=month.year, month=month.month,
                defaults={**snapshot_defaults(row, config, actor, "settings"), "created_by": actor})
            if not added and saved.roster_generation != config["rosterGeneration"]:
                for field, value in snapshot_defaults(row, config, actor, "settings").items():
                    setattr(saved, field, value)
                saved.save()
                added = True
            created += int(added)
        if created:
            views._advance_configuration_revision(revision)
    if created:
        views._invalidate_attendance_group_template_caches()
    return {"month": month.strftime("%Y-%m"), "created": created, "existing": len(people) - created}


def effective_settings(user_ids, year, month, include_month=True):
    """Return time configurations with monthly overrides retaining precedence."""
    from . import views
    if include_month:
        rules = MonthlyRules(date(year, month, 1), user_ids)
        result = {}
        for user_id in user_ids:
            rows = rules.rows.get(str(user_id), [])
            if rows:
                latest = (rows[0].year, rows[0].month)
                departments = {str(r.department_id) for r in rows if (r.year, r.month) == latest}
            else:
                departments = {dept for dept, user in rules.settings if user == str(user_id)}
                departments.update(key.split(":", 1)[0] for kind, key in rules.book.versions
                                   if kind == "person" and key.split(":", 1)[1] == str(user_id))
                departments = departments or {""}
            configs = [rules.resolve(dept, user_id) for dept in departments]
            result[user_id] = views._attendance_config_from_setting_rows([
                {"attendance_enabled": r.get("attendanceEnabled", True), "attendance_time": r["attendanceTime"],
                 "non_attendance_time": r["nonAttendanceTime"]} for r in configs], "", "")
        return result
    rules = PersonalSettings(date(year, month, 1))
    result = {}
    for user_id in user_ids:
        departments = {dept for dept, user in rules.settings if user == str(user_id)} or {""}
        configs = [rules.resolve(dept, user_id) for dept in departments]
        result[user_id] = views._attendance_config_from_setting_rows([
            {"attendance_enabled": r.get("attendanceEnabled", True), "attendance_time": r.get("attendanceTime", ""),
             "non_attendance_time": r.get("nonAttendanceTime", "")} for r in configs], "", "")
    return result


def no_attendance_user_ids(user_ids, year, month):
    """Exempt only the built-in no-attendance assignment for the requested month.

    Zero visits or empty hours alone do not imply membership in that group.
    Monthly snapshots keep historical membership independent of today's setting.
    """
    ids = {str(value) for value in user_ids if value}
    if not ids:
        return set()
    rules = MonthlyRules(date(year, month, 1), ids)
    exempt = set()
    for user_id in ids:
        departments = {str(row.department_id) for row in rules.rows.get(user_id, [])}
        if not departments:
            departments = {dept for dept, user in rules.settings if user == user_id} or {""}
        if all(rules.resolve(dept, user_id).get("isBuiltinGroup", False) for dept in departments):
            exempt.add(user_id)
    return exempt


def save_version(kind, key, when, before, after, actor):
    Version.objects.get_or_create(kind=kind, subject_key=str(key), effective_month=BASE_MONTH,
                                  defaults={"configuration": before, "changed_by": actor})
    Version.objects.update_or_create(kind=kind, subject_key=str(key), effective_month=when,
                                     defaults={"configuration": after, "changed_by": actor})


def remember_legacy_group_update(group, values, actor):
    if group.pk and Version.objects.exists():
        before = group_config(group)
        after = {**before, "name": values["name"], "attendanceTime": values["attendance_time"],
                 "nonAttendanceTime": values["non_attendance_time"], "requiredVisitCount": values["required_visit_count"]}
        save_version("group", group.pk, month_start(), before, after, actor)


def remember_legacy_person_update(setting, group_id, config, actor, *, newly_created=False):
    # Older settings clients update the independent configuration and its target month.
    month = month_start()
    rules = MonthlyRules(month, [str(setting.employee_id)])
    effective = rules.resolve(setting.department_id, setting.employee_id)
    before = rules.book.rule(setting.department_id, setting.employee_id, None) if newly_created else effective.copy()
    save_version("person", person_key(setting.department_id, setting.employee_id), month, before,
                 {**config, "attendanceGroupId": str(group_id or "")}, actor)
    group = rules.book.groups.get(str(group_id or ""))
    effective.update({**config, "attendanceGroupId": str(group_id or ""),
                      "attendanceGroupName": group.name if group else "自定义", "isCustom": False})
    effective = classify_configuration(effective, rules.book.group(group_id))
    effective["source"] = "personal" if effective["isCustom"] else "group"
    PersonalSettings(month).save(setting.employee_id, effective, actor)
    row = {"department": setting.department_name, "businessperson": setting.employee_name}
    Month.objects.update_or_create(department_id=setting.department_id, employee_id=setting.employee_id,
        year=month.year, month=month.month, defaults=snapshot_defaults(row, effective, actor, effective["source"]))


def management_payload(request, month, include_months=False):
    from . import views
    base = views._attendance_group_settings_payload(request, year=month.year, template_mode=True)
    rules = MonthlyRules(month, [r["userId"] for r in base["items"]]) if include_months else PersonalSettings(month)
    book = rules.book
    following = next_month(month)
    future_rules = PersonalSettings(following)
    items = []
    for row in base["items"]:
        key = (row["departmentId"], row["userId"])
        rule = rules.resolve(*key)
        pending_rule = future_rules.resolve(*key)
        pending = ("settings", future_rules.key(row["userId"])) in book.future and book.future[("settings", future_rules.key(row["userId"]))].effective_month == following
        items.append({**row, **rule,
                      "groupRule": book.group(rule["attendanceGroupId"]),
                      "pendingMonth": following.strftime("%Y-%m") if pending else "",
                      "pendingGroupName": pending_rule["attendanceGroupName"] if pending else "",
                      "pendingRequiredVisitCount": pending_rule["requiredVisitCount"] if pending else None,
                      "pendingRule": pending_rule if pending else None,
                      "monthGroupName": rule["attendanceGroupName"] if rule["configured"] else ""})
    groups = []
    for group in book.groups.values():
        config = book.group(group.pk)
        pending = book.future.get(("group", str(group.pk)))
        groups.append({**views._attendance_group_template_payload(group), **config, "id": str(group.pk),
                       "memberCount": sum(r["attendanceGroupId"] == str(group.pk) for r in items),
                       "pendingMonth": pending.effective_month.strftime("%Y-%m") if pending else "",
                       "pendingRule": pending.configuration if pending else None})
    if include_months:
        known = {g["id"] for g in groups}
        for row in items:
            if row["attendanceGroupId"] and row["attendanceGroupId"] not in known:
                known.add(row["attendanceGroupId"])
                groups.append({"id": row["attendanceGroupId"], "name": row["attendanceGroupName"], "isHistorical": True,
                               "memberCount": sum(r["attendanceGroupId"] == row["attendanceGroupId"] for r in items),
                               "requiredVisitCount": row["requiredVisitCount"]})
    return {"month": month.strftime("%Y-%m"), "currentMonth": month_start().strftime("%Y-%m"),
            "months": views._attendance_group_month_summary(month.year, {row["userId"] for row in items}) if include_months else [],
            "items": items, "groups": groups, "departments": base["departments"],
            "revision": base["revision"],
            "groupRevision": views._configuration_revision_value(views.CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES),
            "canEdit": views._crm_request_context(request)["is_admin"], "batchSettingsSupported": True,
            "clockSpanRuleSupported": True}


def valid_month_records(year, employee_ids):
    """Exclude a previous enrollment's future presets from monthly statistics."""
    rows = Month.objects.filter(year=year, employee_id__in=employee_ids)
    invalid = Q()
    for member in Member.objects.filter(employee_id__in=employee_ids, generation__gt=0):
        if year < member.entered_month.year:
            continue
        condition = Q(employee_id=member.employee_id) & ~Q(roster_generation=member.generation)
        if year == member.entered_month.year:
            condition &= Q(month__gte=member.entered_month.month)
        invalid |= condition
    return rows.exclude(invalid)


def checked_rule(data):
    from . import views
    result = {}
    for key in ("attendanceTime", "nonAttendanceTime"):
        if key == "nonAttendanceTime" and data.get("clockSpanRule") is True:
            result[key] = ""
            continue
        raw = str(data.get(key) or "").strip()
        value = views._validate_attendance_time(raw) if raw else ""
        if raw and (not value or len(raw) > 255 or any(part.split("-")[0] >= part.split("-")[-1] for part in value.split(";"))):
            raise ValueError("时间段格式不正确，请填写完整的开始和结束时间")
        if key == "attendanceTime" and value and data.get("clockSpanRule") is True:
            ranges = views._attendance_time_ranges(value)
            value = views._format_minute_ranges([(min(start for start, _ in ranges), max(end for _, end in ranges))])
        result[key] = value
    try:
        count = int(data.get("requiredVisitCount", 0))
    except (ValueError, TypeError):
        raise ValueError("要求拜访次数须为 0–999 的整数")
    if not 0 <= count <= 999 or isinstance(data.get("requiredVisitCount"), float) and data["requiredVisitCount"] != count:
        raise ValueError("要求拜访次数须为 0–999 的整数")
    result["requiredVisitCount"] = count
    return result


def apply_row_settings(data, state, when, actor):
    """Validate every row before saving one atomic batch of explicit snapshots.

    The selected group initializes the form. Its current template (or the
    person's already-applied snapshot) must match an explicit grouped row;
    manually edited rows have no group. Never substitute a future template.
    The API caller owns the transaction and both configuration revision locks.
    """
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) > 2000:
        raise ValueError("请选择 1–2000 名人员后应用")
    allowed = {person_key(row["departmentId"], row["userId"]): row for row in state["items"]}
    groups = {row["id"]: row for row in state["groups"]}
    settings = PersonalSettings(when)
    seen, prepared = set(), []
    for submitted in rows:
        if not isinstance(submitted, dict) or not {"departmentId", "userId", "groupId", "attendanceTime", "nonAttendanceTime", "requiredVisitCount"} <= submitted.keys():
            raise ValueError("人员考勤设置不完整，请刷新后重试")
        key = person_key(submitted["departmentId"], submitted["userId"])
        row = allowed.get(key)
        if row is None:
            raise ValueError("所选人员不在当前可配置范围，请刷新后重试")
        if row["userId"] in seen:
            raise ValueError("同一人员不能重复应用，请刷新后重试")
        seen.add(row["userId"])
        if isinstance(submitted["requiredVisitCount"], bool):
            raise ValueError("要求拜访次数须为 0–999 的整数")
        automatic = {"clockSpanRule": data.get("clockSpanRule") is True}
        rule = checked_rule({**submitted, **automatic})
        group_id = str(submitted["groupId"] or "")
        group = groups.get(group_id)
        if group_id and group is None:
            raise ValueError("考勤分组不存在，请重新选择")
        config = settings.resolve(row["departmentId"], row["userId"])
        if group:
            allowed_rules = [checked_rule({**group, **automatic})]
            if row["attendanceGroupId"] == group_id:
                allowed_rules.append(checked_rule({**row, **automatic}))
            if rule not in allowed_rules:
                raise ValueError(f"{row['businessperson']}的分组内容已变化，请重新选择分组或按个人设置保存")
            config.update(**rule, attendanceGroupId=group_id, attendanceGroupName=group["name"],
                          sourceGroupId=group_id, isCustom=False, hasPersonalVisitCount=False,
                          isBuiltinGroup=bool(group.get("isBuiltin")),
                          excludeFromVisitStats=bool(group.get("excludeFromVisitStats")),
                          attendanceEnabled=True, source="group")
        else:
            config.update(rule)
            config = classify_configuration(config, custom=True)
            config.update(attendanceEnabled=True, source="personal")
        prepared.append((row, config))
    for row, config in prepared:
        settings.save(row["userId"], config, actor)
        Month.objects.update_or_create(department_id=row["departmentId"], employee_id=row["userId"], year=when.year, month=when.month,
                                      defaults=snapshot_defaults(row, config, actor, config["source"]))


def perform_change(request, data, state):
    from . import views
    action = str(data.get("action") or "")
    actor = views._actor(request)
    now = month_start()
    when = parse_month(data.get("effectiveMonth") or now.strftime("%Y-%m"))
    if action not in {"month_override", "apply_group", "apply_settings"} and when not in {now, next_month(now)}:
        raise ValueError("分组调整仅支持本月或下月生效")
    if action == "batch_settings":
        apply_row_settings(data, state, when, actor)
        return
    book = RuleBook(when)
    group_id = str(data.get("groupId") or "")
    group = book.groups.get(group_id)
    if action in {"assign", "save_group", "delete_group", "set_default"} and group_id and group is None:
        raise ValueError("考勤分组不存在，请刷新后重试")
    if action == "save_group":
        if group and group.is_builtin:
            raise ValueError("系统内置考勤分组不可修改")
        name = str(data.get("name") or "").strip()
        if not name or len(name) > 64:
            raise ValueError("请填写 64 字以内的分组名称")
        if Group.objects.filter(name__iexact=name).exclude(pk=group.pk if group else None).exists():
            raise ValueError("分组名称已存在")
        rule = checked_rule(data)
        if group is None:
            group = Group.objects.create(template_key=f"attendance-{uuid.uuid4().hex}", name=name, created_by=actor)
        else:
            save_version("group", group.pk, when, group_config(group),
                         {**rule, "name": name, "attendanceGroupId": str(group.pk), "attendanceEnabled": True}, actor)
        group.name = name
        group.attendance_time = rule["attendanceTime"]
        group.non_attendance_time = rule["nonAttendanceTime"]
        group.required_visit_count = rule["requiredVisitCount"]
        group.updated_by = actor
        group.save()
        return
    if action == "delete_group":
        if not group or group.is_builtin or group.is_default:
            raise ValueError("系统内置分组和默认分组不能删除")
        if Setting.objects.filter(attendance_group=group).exists() or any(
            r["attendanceGroupId"] == group_id or r["pendingGroupName"] == group.name for r in state["items"]
        ):
            raise ValueError("请先将当前和待生效成员移到其他分组")
        Version.objects.get_or_create(kind="group", subject_key=group_id, effective_month=BASE_MONTH,
                                      defaults={"configuration": group_config(group), "changed_by": actor})
        group.delete()
        return
    if action == "set_default":
        if not group:
            raise ValueError("请选择默认分组")
        # Preserve existing implicit assignments; only new personnel inherit the new default.
        for row in state["items"]:
            if not row.get("hasPersonalTemplate"):
                key = person_key(row["departmentId"], row["userId"])
                Version.objects.get_or_create(kind="person", subject_key=key, effective_month=BASE_MONTH,
                    defaults={"configuration": {"attendanceGroupId": row["attendanceGroupId"]}, "changed_by": actor})
        Group.objects.filter(is_default=True).update(is_default=False)
        Group.objects.filter(pk=group.pk).update(is_default=True)
        return
    if action not in {"assign", "person_rule", "person_settings", "month_override", "apply_group", "apply_settings"}:
        raise ValueError("不支持的考勤操作")
    if action == "assign" and not group:
        raise ValueError("请选择目标考勤分组")
    people = data.get("people")
    if not isinstance(people, list) or not people:
        raise ValueError("请先勾选人员")
    allowed = {person_key(r["departmentId"], r["userId"]): r for r in state["items"]}
    selected = {}
    for person in people:
        key = person_key(person.get("departmentId"), person.get("userId")) if isinstance(person, dict) else ""
        if key not in allowed:
            raise ValueError("所选人员不在当前可配置范围，请刷新后重试")
        selected[key] = allowed[key]
    if action != "assign" and when > next_month(now):
        raise ValueError("暂不支持调整下月以后的月份")
    rule = checked_rule(data) if action in {"month_override", "person_rule", "person_settings"} else None
    monthly_rules = MonthlyRules(when, [r["userId"] for r in selected.values()])
    settings_rules = PersonalSettings(when)
    if action == "person_rule" and any(settings_rules.resolve(r["departmentId"], r["userId"]).get("isBuiltinGroup") for r in selected.values()):
        raise ValueError("无考勤分组的拜访次数固定为 0，请先调整分组")
    # Preview conflicts before any mutation; exact selections must be reconfirmed after a revision conflict.
    conflicts = []
    for row in selected.values():
        if Month.objects.filter(department_id=row["departmentId"], employee_id=row["userId"], year=when.year, month=when.month).exists():
            conflicts.append(row["businessperson"])
    if conflicts and action in {"apply_group", "apply_settings"} and not data.get("confirmOverwrite"):
        return JsonResponse({"error": "所选人员已有月度记录，确认后将替换所选月份的考勤配置", "code": "MONTH_OVERRIDE_CONFIRM", "people": conflicts}, status=409)
    for key, row in selected.items():
        config = monthly_rules.resolve(row["departmentId"], row["userId"])
        if action in {"assign", "person_rule", "person_settings"}:
            config = settings_rules.resolve(row["departmentId"], row["userId"])
            if action == "assign":
                template = book.group(group.pk)
                config.update({**template, "attendanceGroupName": template["name"], "isCustom": False,
                               "sourceGroupId": str(group.pk), "hasPersonalVisitCount": False,
                               "isBuiltinGroup": group.is_builtin})
            elif action == "person_settings":
                changed = any(config.get(k) != rule[k] for k in rule)
                config.update(rule)
                config = classify_configuration(config, custom=changed)
            else:
                template = book.group(config.get("sourceGroupId") or config["attendanceGroupId"])
                if views._bool_value(data.get("useGroupDefault"), False) and template:
                    config.update({**template, "attendanceGroupName": template["name"], "isCustom": False,
                                   "hasPersonalVisitCount": False})
                else:
                    changed = config["requiredVisitCount"] != rule["requiredVisitCount"]
                    config["requiredVisitCount"] = rule["requiredVisitCount"]
                    config = classify_configuration(config, custom=changed)
            source = "personal" if config.get("isCustom") else "group"
            config["source"] = source
            settings_rules.save(row["userId"], config, actor)
        elif action == "apply_settings":
            config = settings_rules.resolve(row["departmentId"], row["userId"])
            source = "settings"
        elif action == "apply_group":
            personal = settings_rules.resolve(row["departmentId"], row["userId"])
            template = book.group(config["attendanceGroupId"] or personal.get("sourceGroupId") or personal["attendanceGroupId"])
            if template:
                config.update({**template, "attendanceGroupName": template["name"], "isCustom": False})
            source = "group"
        else:
            changed = any(config.get(k) != rule[k] for k in rule)
            config.update(rule)
            config = classify_configuration(config, custom=changed)
            source = "manual"
        Month.objects.update_or_create(department_id=row["departmentId"], employee_id=row["userId"], year=when.year, month=when.month,
                                      defaults=snapshot_defaults(row, config, actor, source))


@csrf_exempt
@require_http_methods(["GET", "POST"])
def attendance_management(request):
    from . import views
    for check in (views._ensure_crm_access, views._ensure_not_opportunity_readonly):
        denied = check(request)
        if denied is not None:
            return denied
    try:
        if request.method == "GET":
            month = parse_month(request.GET.get("month") or month_start().strftime("%Y-%m"))
            sync_attendance_roster()
            return JsonResponse(management_payload(request, month, request.GET.get("overview") == "1"))
        if not views._crm_request_context(request)["is_admin"]:
            return JsonResponse({"error": "当前账号仅可查看考勤设置"}, status=403)
        data = views._body(request)
        view_month = parse_month(data.get("viewMonth") or month_start().strftime("%Y-%m"))
        with transaction.atomic():
            revision, conflict = views._lock_configuration_revision(data, views.CRM_CONFIGURATION_ATTENDANCE_GROUPS, "考勤设置")
            if conflict is not None:
                return conflict
            group_revision, conflict = views._lock_configuration_revision({"revision": data.get("groupRevision")}, views.CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES, "考勤分组")
            if conflict is not None:
                return conflict
            state = management_payload(request, month_start())
            result = perform_change(request, data, state)
            if result is not None:
                return result
            views._advance_configuration_revision(revision)
            views._advance_configuration_revision(group_revision)
        views._invalidate_attendance_group_template_caches()
        return JsonResponse({"ok": True, **management_payload(request, view_month, bool(data.get("includeMonths")))})
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
