function normalizedId(value) {
  const id = Number(value);
  return Number.isInteger(id) && id > 0 ? id : null;
}

function normalizedIds(values = []) {
  return [...new Set([...values].map(normalizedId).filter(Boolean))];
}

export const HARDWARE_REQUIREMENT_BATCH_CONFIG = Object.freeze({
  entityLabel: "硬件需求",
  idsField: "requirementIds",
  stageIdsField: "stageRequirementIds",
});

export const SOFTWARE_REQUIREMENT_BATCH_CONFIG = Object.freeze({
  entityLabel: "软件需求",
  idsField: "softwareDefectIds",
  stageIdsField: "stageSoftwareDefectIds",
});

function normalizedBatchConfig(config = HARDWARE_REQUIREMENT_BATCH_CONFIG) {
  return {
    ...HARDWARE_REQUIREMENT_BATCH_CONFIG,
    ...(config || {}),
  };
}

export function toggleRequirementBatchSelection(selectedIds, requirementId, selected) {
  const next = new Set(normalizedIds(selectedIds));
  const id = normalizedId(requirementId);
  if (!id) return next;
  if (selected) next.add(id);
  else next.delete(id);
  return next;
}

export function pruneRequirementBatchSelection(selectedIds, visibleIds) {
  const visible = new Set(normalizedIds(visibleIds));
  return new Set(
    [...selectedIds]
      .map(normalizedId)
      .filter((id) => id && visible.has(id)),
  );
}

export function requirementBatchPayload({
  selectedIds = [],
  priority = "",
  stage = "",
  stageRequirementIds,
  config = HARDWARE_REQUIREMENT_BATCH_CONFIG,
} = {}) {
  const { idsField, stageIdsField } = normalizedBatchConfig(config);
  const requirementIds = normalizedIds(selectedIds);
  if (!requirementIds.length) throw new TypeError("Select at least one requirement");
  const priorityValue = String(priority || "").trim();
  const stageValue = String(stage || "").trim();
  if (!priorityValue && !stageValue) {
    throw new TypeError("Select at least one requirement batch value");
  }

  const payload = { [idsField]: requirementIds };
  if (priorityValue) payload.priority = priorityValue;
  if (!stageValue) return payload;

  const stageIds = normalizedIds(
    stageRequirementIds == null ? requirementIds : stageRequirementIds,
  );
  const requirementIdSet = new Set(requirementIds);
  if (stageIds.some((id) => !requirementIdSet.has(id))) {
    throw new TypeError("Stage requirements must belong to the batch selection");
  }
  if (!stageIds.length && !priorityValue) {
    throw new TypeError("Select at least one stage-eligible requirement");
  }

  payload.stage = stageValue;
  if (
    stageIds.length !== requirementIds.length
    || stageIds.some((id) => !requirementIdSet.has(id))
  ) {
    payload[stageIdsField] = stageIds;
  }
  return payload;
}

export function buildRequirementBatchConfirmation({
  selectedIds = [],
  priority = "",
  stage = "",
  stageRequirementIds,
  skippedIds = [],
  config = HARDWARE_REQUIREMENT_BATCH_CONFIG,
} = {}) {
  const batchConfig = normalizedBatchConfig(config);
  const { entityLabel, idsField, stageIdsField } = batchConfig;
  const payload = requirementBatchPayload({
    selectedIds,
    priority,
    stage,
    stageRequirementIds,
    config: batchConfig,
  });
  const hasPriority = Boolean(payload.priority);
  const hasStage = Boolean(payload.stage);
  const priorityRequirementIds = hasPriority ? [...payload[idsField]] : [];
  const stageProcessedIds = hasStage
    ? [...(payload[stageIdsField] ?? payload[idsField])]
    : [];
  const skippedRequirementIds = hasStage ? normalizedIds(skippedIds) : [];
  const stageImpactMessage = stageProcessedIds.length
    ? `阶段变更会立即更新${entityLabel}所在分栏及相关统计。`
    : "";

  let title;
  let message;
  let confirmText;
  if (hasPriority && hasStage) {
    title = `确认批量设置${entityLabel}优先级和阶段？`;
    confirmText = "确认批量设置";
    if (stageProcessedIds.length) {
      message = `将为 ${priorityRequirementIds.length} 条${entityLabel}把${entityLabel}优先级设置为“${payload.priority}”，并为 ${stageProcessedIds.length} 条可流转${entityLabel}把${entityLabel}阶段设置为“${payload.stage}”。`;
    } else {
      message = `将为 ${priorityRequirementIds.length} 条${entityLabel}把${entityLabel}优先级设置为“${payload.priority}”。目标阶段“${payload.stage}”没有可流转${entityLabel}。`;
    }
  } else if (hasStage) {
    title = `确认批量设置${entityLabel}阶段？`;
    confirmText = "确认设置阶段";
    message = `将为 ${stageProcessedIds.length} 条${skippedRequirementIds.length ? "可流转" : ""}${entityLabel}把${entityLabel}阶段设置为“${payload.stage}”。`;
  } else {
    title = `确认批量设置${entityLabel}优先级？`;
    confirmText = "确认设置优先级";
    message = `将为 ${priorityRequirementIds.length} 条${entityLabel}把${entityLabel}优先级设置为“${payload.priority}”。`;
  }
  if (skippedRequirementIds.length) {
    message += `另有 ${skippedRequirementIds.length} 条${entityLabel}不符合阶段流转条件，将跳过阶段设置。`;
  }
  message += stageImpactMessage;

  return {
    payload,
    hasPriority,
    hasStage,
    priorityRequirementIds,
    stageRequirementIds: stageProcessedIds,
    skippedRequirementIds,
    title,
    message,
    confirmText,
  };
}

export function requirementBatchSelectionAfterSuccess(confirmation = {}) {
  if (!confirmation.hasStage) return new Set();
  return new Set(
    (confirmation.skippedRequirementIds || [])
      .map(normalizedId)
      .filter(Boolean),
  );
}

export function requirementBatchTargetsAfterSuccess(confirmation = {}, currentTargets = {}) {
  if (confirmation.hasPriority) {
    return { priority: "", stage: "" };
  }
  return {
    priority: String(currentTargets.priority || ""),
    stage: confirmation.hasStage ? "" : String(currentTargets.stage || ""),
  };
}

export function requirementBatchSuccessMessage(
  confirmation = {},
  config = HARDWARE_REQUIREMENT_BATCH_CONFIG,
) {
  const { entityLabel } = normalizedBatchConfig(config);
  const priorityCount = confirmation.priorityRequirementIds?.length || 0;
  const stageCount = confirmation.stageRequirementIds?.length || 0;
  const skippedCount = confirmation.skippedRequirementIds?.length || 0;
  let message = "";
  if (confirmation.hasPriority) {
    message = `已为 ${priorityCount} 条${entityLabel}设置${entityLabel}优先级`;
  }
  if (confirmation.hasStage && stageCount) {
    message += `${message ? "，并" : "已"}为 ${stageCount} 条${entityLabel}设置${entityLabel}阶段`;
  }
  if (confirmation.hasStage && !stageCount) {
    message += `${message ? "；" : ""}没有${entityLabel}符合阶段流转条件`;
  }
  if (skippedCount) {
    message += `，${skippedCount} 条${entityLabel}已跳过阶段设置`;
  }
  return message;
}
