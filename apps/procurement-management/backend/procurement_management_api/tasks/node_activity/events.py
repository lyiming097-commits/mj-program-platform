"""Small, read-only event contract shared by the source projections."""
from django.utils import timezone
from django.utils.dateparse import parse_datetime


class Events:
    def __init__(self, ctx):
        self.ctx = ctx
        self.rows = []

    def add(self, key, node, text, at, *, user=None, number="", result="",
            action="", source="采购", time_label="操作时间"):
        from ..execution_detail import _person

        # Service identities identify importers, never the warehouse operator.
        by = (_person(self.ctx, user) or str(user)) if user and not str(user).startswith("service:") else ""
        self.rows.append({"id": str(key), "nodeId": node, "text": text,
                          "by": by or ("来源未提供" if source == "仓储" else "未记录"),
                          "time": at, "timeLabel": time_label, "documentNumber": number,
                          "result": result, "action": action, "source": source})


def sort_key(row):
    value = row["time"]
    at = parse_datetime(value) if isinstance(value, str) else value
    if at and timezone.is_naive(at):
        at = timezone.make_aware(at)
    return (at.timestamp() if at else float("-inf"), row["id"])
