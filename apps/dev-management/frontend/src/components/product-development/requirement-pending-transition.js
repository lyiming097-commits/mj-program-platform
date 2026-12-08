export const REQUIREMENT_PENDING_FIELDS_ERROR_CODE = "REQUIREMENT_PENDING_FIELDS_REQUIRED";

export const REQUIREMENT_PLANNING_FIELDS = Object.freeze([
  { key: "requirementType", label: "硬件需求类型" },
  { key: "priority", label: "优先级" },
]);

function optionValues(options = []) {
  return new Set(options.map((option) => String(option?.value ?? option ?? "")).filter(Boolean));
}

export function missingRequirementPlanningFields(requirement = {}, {
  requirementTypes = [],
  priorities = [],
} = {}) {
  const typeValues = optionValues(requirementTypes);
  const priorityValues = optionValues(priorities);
  return REQUIREMENT_PLANNING_FIELDS
    .filter(({ key }) => {
      const value = String(requirement?.[key] ?? "").trim();
      if (!value) return true;
      if (key === "requirementType" && typeValues.size) return !typeValues.has(value);
      if (key === "priority" && priorityValues.size) return !priorityValues.has(value);
      return false;
    })
    .map(({ label }) => label);
}

export function pendingRequirementFieldsMessage(targetStage, missingFields = []) {
  const suffix = missingFields.length ? `：${missingFields.join("、")}` : "";
  return `进入“${targetStage}”前请补充以下必填信息${suffix}`;
}

export function missingRequirementPlanningFieldsFromError(error) {
  if (error?.code !== REQUIREMENT_PENDING_FIELDS_ERROR_CODE) return [];
  const details = String(error?.message || "").split("：").at(-1) || "";
  return details.split("、").map((field) => field.trim()).filter(Boolean);
}
