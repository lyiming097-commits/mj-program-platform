"""Conservative suggestions only; no terms become active until an explicit save."""
import re
from decimal import Decimal
import calendar
from datetime import timedelta
from ..shared.errors import require


def due_date(base, rule, days=None, day=None, manual=None):
    require(base is not None, '请填写结算基准日期')
    if rule == 'manual':
        require(manual is not None, '请填写约定结算日期')
        return manual
    if rule == 'next_month_day':
        require(day is not None and 1 <= day <= 31, '请填写次月结算日（1–31）')
        next_month = base.replace(day=28) + timedelta(days=4)
        return next_month.replace(day=min(day, calendar.monthrange(next_month.year, next_month.month)[1]))
    require(rule in ('month_end_days', 'occurrence_days') and days is not None and 0 <= days <= 365, '请确认有效的结算规则及天数')
    origin = base.replace(day=calendar.monthrange(base.year, base.month)[1]) if rule == 'month_end_days' else base
    return origin + timedelta(days=days)


def suggest(text):
    result={}
    for field,pattern in [('prepayPercent',r'(?:预付|订金|定金)[^\d%％]{0,8}(\d+(?:\.\d+)?)\s*[%％]'),('retentionPercent',r'(?:质保|尾保)[^\d%％]{0,8}(\d+(?:\.\d+)?)\s*[%％]')]:
        match=re.search(pattern,text)
        if match and Decimal(match.group(1))<=100:result[field]=match.group(1)
    monthly=re.search(r'月结\s*(\d{1,3})\s*(?:天|日)',text)
    if monthly and 0<int(monthly.group(1))<=365:result.update(maturityBasis='monthly',monthlyDays=int(monthly.group(1)))
    return {'suggestions':result,'sourceText':text,'requiresConfirmation':True,'applied':False}
