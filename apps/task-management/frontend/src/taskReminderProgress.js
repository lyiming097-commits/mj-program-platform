// Only the reminder's trigger snapshot determines its registration requirement.
// The live task deadline may have changed since the event was created.
export function reminderTriggerDays(item) {
  const days = item?.remainingDays;
  if ((typeof days === "number" || (typeof days === "string" && /^-?\d+$/.test(days)))
    && Number.isSafeInteger(Number(days))) return Number(days);
  const stamp = value => {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return NaN;
    const time = Date.parse(`${value}T00:00:00Z`);
    return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === value ? time : NaN;
  };
  const remaining = (stamp(item?.dueDate) - stamp(item?.milestoneDate)) / 86400000;
  return Number.isSafeInteger(remaining) ? remaining : null;
}

export function reminderRequiresProgress(item) {
  const days = reminderTriggerDays(item);
  return days === null ? item?.requiresProgress === true : days > 0 && days % 10 === 0;
}
