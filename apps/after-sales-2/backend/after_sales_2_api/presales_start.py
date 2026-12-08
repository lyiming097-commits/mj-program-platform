"""Authoritative presales start date; never manufacture missing history."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from django.utils.dateparse import parse_datetime

BASIS = "crmSchemePenetration"
NOTE = "CRM首次进入方案渗透；非CRM本地实际启动日期；缺失不使用创建日期"


def start_fields(source_crm_id, snapshot, actual_start_date):
    source = "crmSchemePenetration" if source_crm_id else "localActualStart"
    raw = (snapshot or {}).get("schemePenetrationAt") if source_crm_id else actual_start_date
    day = None
    try:
        if isinstance(raw, datetime):
            day = raw.astimezone(ZoneInfo("Asia/Shanghai")).date()
        elif isinstance(raw, date):
            day = raw
        elif isinstance(raw, str) and raw:
            if len(raw) == 10:
                day = date.fromisoformat(raw)
            else:
                value = parse_datetime(raw)
                if value is not None:
                    if value.tzinfo is None:
                        value = value.replace(tzinfo=ZoneInfo("Asia/Shanghai"))
                    day = value.astimezone(ZoneInfo("Asia/Shanghai")).date()
    except (ValueError, TypeError, OverflowError):
        pass
    return {"presalesStartedAt": day.isoformat() if day else None,
            "presalesStartSource": source, "presalesStartBasis": BASIS}


def project_start_fields(project):
    return start_fields(project.source_crm_id, project.crm_snapshot, project.actual_start_date)
