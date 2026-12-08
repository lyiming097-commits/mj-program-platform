import { currentDevelopmentPeriod, isSelectableRequirementDevelopmentPeriod } from "./requirement-development-period.js";
import { validCalendarDay } from "./project-month-groups.js";

export function projectRequirementDefaultMonth(project, currentPeriod = currentDevelopmentPeriod()) {
  const startMonth = validCalendarDay(project?.start).slice(0, 7);
  return startMonth > currentPeriod ? startMonth : currentPeriod;
}

export function requirementCreateErrors(draft, { typeOptions, currentPeriod, kind = "hardware" }) {
  const label = kind === "software" ? "软件" : "硬件";
  const errors = {};
  if (!String(draft.title || "").trim()) errors.title = `请先填写${label}需求名称`;
  if (!typeOptions.includes(draft.requirementType)) errors.requirementType = `请选择${label}需求类型`;
  if (!isSelectableRequirementDevelopmentPeriod(draft.targetMonth, currentPeriod)) errors.targetMonth = "请选择执行月份";
  return errors;
}
