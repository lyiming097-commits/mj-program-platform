from datetime import timedelta
from math import ceil


def count_working_dates_after(start, end):
    """Count Monday-Saturday dates in (start, end] without expanding the range."""
    span = max(0, (end - start).days)
    weeks, remainder = divmod(span, 7)
    return weeks * 6 + sum((start.weekday() + offset) % 7 != 6 for offset in range(1, remainder + 1))


def working_date_after(start, ordinal):
    first = start + timedelta(days=1)
    if first.weekday() == 6:
        first += timedelta(days=1)
    offset = ordinal - 1
    return first + timedelta(days=offset + (first.weekday() + offset) // 6)


def project_stage_schedule(stages, start, due, *, overwrite_manual=False):
    """Calculate automatic dates and human-readable conflicts without mutating stages."""
    automatic = {stage.pk: None for stage in stages if overwrite_manual or not stage.planned_due_manual}
    warnings = []
    if not start or not due:
        return automatic, warnings
    if due < start:
        return automatic, [
            f"项目开始日期为 {start}，正式上市日期为 {due}，上市日期早于开始日期，无法自动排期。请修改项目日期。"
        ]

    anchors = [(0, start, "项目开始日期", True)]
    if not overwrite_manual:
        anchors.extend(
            (index, stage.planned_due_date, stage.name, False)
            for index, stage in enumerate(stages, 1)
            if stage.planned_due_manual and stage.planned_due_date
        )
    anchors.append((len(stages) + 1, due, "正式上市日期", True))

    invalid = set()
    for index, (_, date, name, _) in enumerate(anchors[1:-1], 1):
        if date <= start:
            invalid.add(index)
            warnings.append(
                f"节点“{name}”的手工需要完成时间为 {date}，早于或等于项目开始日期 {start}，"
                f"相关区间无法自动排期。请将节点日期改到 {start} 之后，或选择"
                "“自动排期 → 覆盖手工日期”（将重新计算所有手工节点）。"
            )
        elif date > due:
            invalid.add(index)
            warnings.append(
                f"节点“{name}”的手工需要完成时间为 {date}，晚于项目正式上市日期 {due}，"
                f"相关区间无法自动排期。请将节点日期改为不晚于 {due}，或选择"
                "“自动排期 → 覆盖手工日期”（将重新计算所有手工节点）。"
            )

    for index in range(len(anchors) - 1):
        left_pos, left_date, left_name, _ = anchors[index]
        right_pos, right_date, right_name, right_is_boundary = anchors[index + 1]
        segment = [stage for stage in stages[left_pos:right_pos - 1] if stage.pk in automatic]
        if right_date < left_date or index in invalid or index + 1 in invalid:
            if right_date < left_date and index not in invalid and index + 1 not in invalid:
                warnings.append(
                    f"节点“{left_name}”的手工需要完成时间 {left_date} 晚于后续节点“{right_name}”"
                    f"的手工需要完成时间 {right_date}，两节点间无法自动排期。请按节点顺序调整日期，"
                    "或选择“自动排期 → 覆盖手工日期”（将重新计算所有手工节点）。"
                )
            continue
        if not segment:
            continue
        workday_count = count_working_dates_after(left_date, right_date)
        if not workday_count:
            interval = f"“{left_name}”（{left_date}）至“{right_name}”（{right_date}）"
            # The last automatic node is the user's chosen launch date, including Sundays.
            if right_is_boundary and right_pos == len(stages) + 1 and right_date > left_date:
                automatic[segment[-1].pk] = due
                skipped = (
                    f"前 {len(segment) - 1} 个自动节点未排期；" if len(segment) > 1 else ""
                )
                warnings.append(
                    f"{interval}没有可分配的周一至周六工作日，{skipped}"
                    f"最后一个自动节点“{segment[-1].name}”仍按正式上市日期 {due} 填写。请调整区间边界日期。"
                )
            else:
                warnings.append(
                    f"{interval}没有可分配的周一至周六工作日，区间内 {len(segment)} 个自动节点未排期。"
                    "请调整区间边界日期。"
                )
            continue
        weights = [max(0, stage.estimated_days or 0) for stage in segment]
        if not any(weights):
            weights = [1] * len(segment)
        total = sum(weights)
        cumulative = 0
        for stage, weight in zip(segment, weights):
            cumulative += weight
            workday_ordinal = max(1, ceil(cumulative * workday_count / total))
            automatic[stage.pk] = working_date_after(left_date, workday_ordinal)
        if right_is_boundary and right_pos == len(stages) + 1:
            automatic[segment[-1].pk] = due
    return automatic, warnings
