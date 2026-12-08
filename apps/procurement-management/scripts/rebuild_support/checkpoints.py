"""Recovery decisions for destructive stages; never accept a fresh plan on resume."""


def reset_plan(report, app, current):
    plans = report.setdefault("resetPlans", {})
    previous = plans.setdefault(app, current)
    if previous["planHash"] == current["planHash"]:
        return previous, False
    if any(current.get("deleteCounts", {}).values()):
        raise RuntimeError("清理断点后出现新业务记录或原数据变化，拒绝重新清理：" + app)
    if previous["preserved"] != current["preserved"]:
        raise RuntimeError("清理断点后的保留配置发生变化：" + app)
    # A local reset is atomic: all target tables empty means it committed.
    return previous, True
