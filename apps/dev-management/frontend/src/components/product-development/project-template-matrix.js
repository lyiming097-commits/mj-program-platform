export const TEMPLATE_LIFECYCLE_PERIODS = Object.freeze([
  Object.freeze({ value: "early", label: "前期" }),
  Object.freeze({ value: "early_middle", label: "前中期" }),
  Object.freeze({ value: "middle", label: "中期" }),
  Object.freeze({ value: "middle_late", label: "中后期" }),
  Object.freeze({ value: "late", label: "末期" }),
]);

export const CORE_TEMPLATE_TYPES = Object.freeze([
  Object.freeze({ key: "base-hardware-improvement-v1", value: "硬件优化修复", label: "硬件优化修复" }),
  Object.freeze({ key: "base-hardware-new-v1", value: "硬件新开发", label: "硬件新开发" }),
  Object.freeze({ key: "base-software-improvement-v1", value: "软件优化修复", label: "软件优化修复" }),
  Object.freeze({ key: "base-software-new-v1", value: "软件新开发", label: "软件新开发" }),
]);

export const TEMPLATE_MATRIX_METRICS = Object.freeze({
  workTypeWidth: 210,
  nodeCardWidth: 210,
  nodeCardMinHeight: 104,
  nodeGap: 9,
  periodCellPadding: 10,
  periodInlinePadding: 20,
  periodMinWidth: 230,
});

const PERIOD_VALUES = new Set(TEMPLATE_LIFECYCLE_PERIODS.map((period) => period.value));
const CORE_TYPE_LABELS = new Map(CORE_TEMPLATE_TYPES.map((type) => [type.value, type.label]));

export function lifecyclePeriodForSequence(sequenceNo) {
  const sequence = Number(sequenceNo);
  return TEMPLATE_LIFECYCLE_PERIODS[Math.min(Math.max(sequence - 1, 0), 4)]?.value || "early";
}

export function normalizeLifecyclePeriod(value, sequenceNo = 1) {
  return PERIOD_VALUES.has(value) ? value : lifecyclePeriodForSequence(sequenceNo);
}

export function templateTypeLabel(type) {
  return CORE_TYPE_LABELS.get(type) || String(type || "");
}

export function orderedTemplateTypes(templates = {}) {
  const entries = Object.entries(templates);
  const used = new Set();
  const core = CORE_TEMPLATE_TYPES.flatMap((definition) => {
    const stableMatch = entries.find(([, template]) => template?.key === definition.key);
    const fallbackMatch = stableMatch || entries.find(([type]) => type === definition.value);
    if (!fallbackMatch || used.has(fallbackMatch[0])) return [];
    used.add(fallbackMatch[0]);
    return [fallbackMatch[0]];
  });
  const extensions = entries
    .map(([type]) => type)
    .filter((type) => !used.has(type))
    .sort((left, right) => left.localeCompare(right, "zh-CN"));
  return [...core, ...extensions];
}

export function normalizeTemplateStageOrder(stages = []) {
  const buckets = new Map(TEMPLATE_LIFECYCLE_PERIODS.map((period) => [period.value, []]));
  [...stages]
    .sort((left, right) => Number(left.sequenceNo || 0) - Number(right.sequenceNo || 0))
    .forEach((stage, index) => {
      const period = normalizeLifecyclePeriod(stage.lifecyclePeriod, stage.sequenceNo || index + 1);
      buckets.get(period).push({ ...stage, lifecyclePeriod: period });
    });
  return TEMPLATE_LIFECYCLE_PERIODS
    .flatMap((period) => buckets.get(period.value))
    .map((stage, index) => ({ ...stage, sequenceNo: index + 1 }));
}

function resequenceTemplateStages(stages = []) {
  return stages.map((stage, index) => ({ ...stage, sequenceNo: index + 1 }));
}

export function stagesForLifecyclePeriod(stages = [], period) {
  return normalizeTemplateStageOrder(stages).filter((stage) => stage.lifecyclePeriod === period);
}

function templateLineKey(line) {
  return String(line?._uiKey || line?.taskKey || line?.outputKey || "");
}

export function reorderTemplateLine(lines = [], sourceKey, targetKey, placement = "after") {
  const ordered = Array.isArray(lines) ? [...lines] : [];
  const sourceIndex = ordered.findIndex((line) => templateLineKey(line) === String(sourceKey));
  const targetIndex = ordered.findIndex((line) => templateLineKey(line) === String(targetKey));
  if (sourceIndex < 0 || targetIndex < 0 || sourceIndex === targetIndex) return ordered;

  const [source] = ordered.splice(sourceIndex, 1);
  const adjustedTargetIndex = ordered.findIndex((line) => templateLineKey(line) === String(targetKey));
  if (adjustedTargetIndex < 0) return lines;
  ordered.splice(adjustedTargetIndex + (placement === "after" ? 1 : 0), 0, source);
  return ordered;
}

export function templatePeriodColumnWidths(
  templates = {},
  templateTypes = Object.keys(templates),
  metrics = TEMPLATE_MATRIX_METRICS,
) {
  return Object.fromEntries(TEMPLATE_LIFECYCLE_PERIODS.map(({ value }) => {
    const maxNodeCount = templateTypes.reduce((maximum, templateType) => {
      const count = stagesForLifecyclePeriod(templates[templateType]?.stages || [], value).length;
      return Math.max(maximum, count);
    }, 0);
    const contentWidth = maxNodeCount > 0
      ? (maxNodeCount * metrics.nodeCardWidth)
        + ((maxNodeCount - 1) * metrics.nodeGap)
        + metrics.periodInlinePadding
      : 0;
    return [value, Math.max(metrics.periodMinWidth, contentWidth)];
  }));
}

export function moveTemplateStage(
  stages,
  sourceKey,
  targetPeriod,
  targetKey = "",
  placement = "after",
) {
  if (!PERIOD_VALUES.has(targetPeriod)) return normalizeTemplateStageOrder(stages);
  const ordered = normalizeTemplateStageOrder(stages);
  const sourceIndex = ordered.findIndex((stage) => String(stage.stageKey) === String(sourceKey));
  if (sourceIndex < 0) return ordered;

  const [source] = ordered.splice(sourceIndex, 1);
  source.lifecyclePeriod = targetPeriod;
  const targetIndex = targetKey
    ? ordered.findIndex((stage) => String(stage.stageKey) === String(targetKey))
    : -1;

  if (targetIndex >= 0 && ordered[targetIndex].lifecyclePeriod === targetPeriod) {
    ordered.splice(targetIndex + (placement === "after" ? 1 : 0), 0, source);
  } else {
    const lastTargetIndex = ordered.reduce(
      (lastIndex, stage, index) => stage.lifecyclePeriod === targetPeriod ? index : lastIndex,
      -1,
    );
    if (lastTargetIndex >= 0) ordered.splice(lastTargetIndex + 1, 0, source);
    else {
      const targetPeriodIndex = TEMPLATE_LIFECYCLE_PERIODS.findIndex((item) => item.value === targetPeriod);
      const insertionIndex = ordered.findIndex((stage) => (
        TEMPLATE_LIFECYCLE_PERIODS.findIndex((item) => item.value === stage.lifecyclePeriod) > targetPeriodIndex
      ));
      ordered.splice(insertionIndex < 0 ? ordered.length : insertionIndex, 0, source);
    }
  }
  return resequenceTemplateStages(ordered);
}
