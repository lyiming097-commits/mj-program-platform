function stageIdKey(value) {
  if (value === undefined || value === null || value === "") return "";
  return String(value);
}

function eventTimestamp(value) {
  if (value instanceof Date) {
    const timestamp = value.getTime();
    return Number.isFinite(timestamp) ? timestamp : null;
  }
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  if (!value) return null;
  const timestamp = Date.parse(String(value));
  return Number.isFinite(timestamp) ? timestamp : null;
}

const PROJECT_PROGRESS_TIME_ZONE = "Asia/Shanghai";
const projectProgressDateFormatter = new Intl.DateTimeFormat("zh-CN", {
  timeZone: PROJECT_PROGRESS_TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

function calendarDate(match) {
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const lastDay = new Date(0);
  lastDay.setFullYear(year, month, 0);
  if (month < 1 || month > 12 || day < 1 || day > lastDay.getDate()) return null;
  return `${match[1]}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function projectProgressDateTime(value) {
  const source = String(value || "").trim();
  const dateMatch = source.match(/^(\d{4})-(\d{1,2})-(\d{1,2})[T ]\d{1,2}:\d{2}/);
  if (!dateMatch || !calendarDate(dateMatch)) return null;
  const normalized = source.replace(" ", "T");
  const zoned = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(normalized)
    ? normalized
    : `${normalized}+08:00`;
  const date = new Date(zoned);
  return Number.isNaN(date.getTime()) ? null : date;
}

function shanghaiDate(value) {
  const date = projectProgressDateTime(value);
  if (!date) return null;
  const parts = Object.fromEntries(
    projectProgressDateFormatter.formatToParts(date)
      .filter((part) => part.type !== "literal")
      .map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function formatProjectProgressTime(value) {
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) return "未记录时间";
    return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
  }
  if (!value) return "未记录时间";
  const source = String(value).trim();
  const dateMatch = source.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (dateMatch) return calendarDate(dateMatch) || "未记录时间";
  return shanghaiDate(source) || "未记录时间";
}

function compareEvents(left, right) {
  const leftTime = eventTimestamp(left.time);
  const rightTime = eventTimestamp(right.time);
  if (leftTime !== null && rightTime !== null && leftTime !== rightTime) return leftTime - rightTime;
  if (leftTime !== null && rightTime === null) return -1;
  if (leftTime === null && rightTime !== null) return 1;
  return left.sourceIndex - right.sourceIndex;
}

function stageSequence(stage, originalIndex) {
  const sequence = Number(stage?.sequenceNo);
  return Number.isFinite(sequence) && sequence > 0 ? sequence : originalIndex + 1;
}

function dateOnly(value) {
  const source = String(value || "");
  const exactMatch = source.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (exactMatch) {
    return `${exactMatch[1]}-${String(exactMatch[2]).padStart(2, "0")}-${String(exactMatch[3]).padStart(2, "0")}`;
  }
  const zonedDate = shanghaiDate(source);
  if (zonedDate) return zonedDate;
  const match = source.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/);
  if (!match) return "";
  return `${match[1]}-${String(match[2]).padStart(2, "0")}-${String(match[3]).padStart(2, "0")}`;
}

function stageDefaultTime(stage, state) {
  if (state === "pending") return stage?.plannedStart || stage?.plannedDue || "";
  return stage?.actualStart || stage?.actualEnd || stage?.plannedStart || stage?.plannedDue || "";
}

export function buildProjectTransitionTiming(item = {}, plannedDate = "") {
  if (item.action === "rollback") {
    return {
      time: item.createdAt || item.actualDate,
      meta: [
        { label: "计划完成", value: item.plannedDate || plannedDate },
        { label: "回退时间", value: item.actualDate || item.createdAt },
      ],
    };
  }
  const advanceDate = dateOnly(item.actualDate) || dateOnly(item.createdAt);
  return {
    time: advanceDate,
    meta: [{ label: "推进时间", value: advanceDate }],
  };
}

export function orderProjectProgressItems({
  stages = [],
  transitions = [],
  progressLogs = [],
  currentStageId = null,
  currentStageIndex = 0,
  projectCompleted = false,
} = {}) {
  const orderedStages = stages
    .map((stage, originalIndex) => ({
      stage,
      originalIndex,
      sequence: stageSequence(stage, originalIndex),
    }))
    .sort((left, right) => left.sequence - right.sequence || left.originalIndex - right.originalIndex);
  const stageIndexById = new Map();
  orderedStages.forEach((entry, orderedIndex) => {
    const key = stageIdKey(entry.stage?.id);
    if (key) stageIndexById.set(key, orderedIndex);
  });

  const explicitCurrentIndex = stageIndexById.get(stageIdKey(currentStageId));
  const originalCurrentIndex = orderedStages.findIndex((entry) => entry.originalIndex === Number(currentStageIndex));
  const resolvedCurrentIndex = explicitCurrentIndex
    ?? (originalCurrentIndex >= 0 ? originalCurrentIndex : Math.min(Math.max(Number(currentStageIndex) || 0, 0), Math.max(orderedStages.length - 1, 0)));
  let sourceIndex = 0;
  const transitionEvents = transitions.map((item) => ({
    type: "transition",
    item,
    fromIndex: stageIndexById.get(stageIdKey(item?.fromStageId)),
    toIndex: stageIndexById.get(stageIdKey(item?.toStageId)),
    time: item?.createdAt || item?.actualDate,
    sourceIndex: sourceIndex++,
  }));
  const logEvents = progressLogs.map((item) => ({
    type: "log",
    item,
    stageIndex: stageIndexById.get(stageIdKey(item?.stageId)),
    time: item?.createdAt,
    sourceIndex: sourceIndex++,
  }));

  const occurrenceCounts = new Map();
  const stageEntry = (orderedIndex, state, time = "", source = "history") => {
    const entry = orderedStages[orderedIndex];
    if (!entry) return null;
    const occurrence = (occurrenceCounts.get(orderedIndex) || 0) + 1;
    occurrenceCounts.set(orderedIndex, occurrence);
    return {
      type: "stage",
      key: `stage-${entry.stage?.id ?? entry.originalIndex}-${occurrence}`,
      stage: entry.stage,
      stageIndex: entry.originalIndex,
      displayIndex: orderedIndex,
      state,
      source,
      time: time || stageDefaultTime(entry.stage, state),
    };
  };

  if (!transitionEvents.length) {
    const logsByStage = new Map(orderedStages.map((_entry, index) => [index, []]));
    const unassignedLogs = [];
    logEvents.forEach((event) => {
      if (event.stageIndex === undefined) unassignedLogs.push(event);
      else logsByStage.get(event.stageIndex).push(event);
    });
    const result = [];
    orderedStages.forEach((_entry, orderedIndex) => {
      const state = projectCompleted || orderedIndex < resolvedCurrentIndex
        ? "complete"
        : orderedIndex === resolvedCurrentIndex ? "current" : "pending";
      result.push(stageEntry(orderedIndex, state, "", "snapshot"));
      result.push(...logsByStage.get(orderedIndex).sort(compareEvents));
    });
    result.push(...unassignedLogs.sort(compareEvents));
    return result.filter(Boolean);
  }

  const events = [...transitionEvents, ...logEvents].sort(compareEvents);
  const firstKnownTransition = events.find((event) => (
    event.type === "transition" && (event.fromIndex !== undefined || event.toIndex !== undefined)
  ));
  const firstKnownLog = events.find((event) => event.type === "log" && event.stageIndex !== undefined);
  const startIndex = firstKnownTransition?.fromIndex
    ?? firstKnownTransition?.toIndex
    ?? firstKnownLog?.stageIndex
    ?? resolvedCurrentIndex;
  const result = [];
  for (let index = 0; index < startIndex; index += 1) {
    result.push(stageEntry(index, "complete", "", "snapshot"));
  }

  let activeStage = stageEntry(startIndex, "current", "", "history");
  if (activeStage) result.push(activeStage);
  events.forEach((event) => {
    if (event.type === "log") {
      result.push(event);
      return;
    }
    if (event.fromIndex === undefined && event.toIndex === undefined) {
      result.push(event);
      return;
    }

    if (event.fromIndex !== undefined && activeStage?.displayIndex !== event.fromIndex) {
      if (activeStage?.state === "current") activeStage.state = "complete";
      activeStage = stageEntry(event.fromIndex, "current", event.time, "history");
      if (activeStage) result.push(activeStage);
    }
    if (activeStage && (event.fromIndex === undefined || activeStage.displayIndex === event.fromIndex)) {
      activeStage.state = event.item?.action === "rollback" ? "rollback" : "complete";
    }
    result.push(event);
    activeStage = event.toIndex === undefined
      ? null
      : stageEntry(event.toIndex, "current", event.time, "history");
    if (activeStage) result.push(activeStage);
  });

  if (projectCompleted) {
    if (activeStage?.state === "current") activeStage.state = "complete";
  } else {
    if (activeStage?.displayIndex === resolvedCurrentIndex) {
      activeStage.state = "current";
    } else {
      if (activeStage?.state === "current") activeStage.state = "complete";
      activeStage = stageEntry(resolvedCurrentIndex, "current", "", "snapshot");
      if (activeStage) result.push(activeStage);
    }
    for (let index = resolvedCurrentIndex + 1; index < orderedStages.length; index += 1) {
      result.push(stageEntry(index, "pending", "", "future"));
    }
  }
  return result.filter(Boolean);
}

function projectStageName(stages, id, fallback = "未指定节点") {
  const stage = stages.find((item) => stageIdKey(item?.id) === stageIdKey(id));
  return stage?.name || fallback;
}

function projectStagePlannedDate(project, stage, originalIndex) {
  return stage?.plannedDue || project?.stageDueDates?.[originalIndex] || "";
}

function transitionDisplayDate(item) {
  if (item?.action === "rollback") return item.actualDate || item.createdAt;
  return dateOnly(item?.actualDate) || dateOnly(item?.createdAt);
}

export function buildProjectProgressRecords(project, { completedStatuses = [] } = {}) {
  if (!project) return [];
  const stages = Array.isArray(project.stages) ? project.stages : [];
  const projectCompleted = completedStatuses.includes(project.status);
  const ownerFallback = project.owner || "未指定";
  const records = [];

  orderProjectProgressItems({
    stages,
    transitions: project.transitions || [],
    progressLogs: project.progressLogs || [],
    currentStageId: project.currentStageId,
    currentStageIndex: project.stageIndex,
    projectCompleted,
  }).forEach((entry) => {
    if (entry.type === "stage") {
      if (entry.state === "pending") return;
      const presentation = {
        complete: { kind: "complete", statusLabel: "已完成", statusTone: "done" },
        rollback: { kind: "rollback", statusLabel: "已回退", statusTone: "warn" },
        current: { kind: "current", statusLabel: "进行中", statusTone: "active" },
      }[entry.state] || { kind: "current", statusLabel: "进行中", statusTone: "active" };
      records.push({
        id: entry.key,
        recordType: "stage",
        kind: presentation.kind,
        sequence: String(entry.displayIndex + 1).padStart(2, "0"),
        title: entry.stage?.name || `节点 ${entry.displayIndex + 1}`,
        statusLabel: presentation.statusLabel,
        statusTone: presentation.statusTone,
        owner: entry.stage?.owner || ownerFallback,
        plannedDate: projectStagePlannedDate(project, entry.stage, entry.stageIndex),
        actualDate: entry.stage?.actualEnd || "",
      });
      return;
    }

    const item = entry.item || {};
    if (entry.type === "log") {
      records.push({
        id: `log-${item.id}`,
        recordType: "log",
        kind: item.type === "风险" ? "risk" : "log",
        typeLabel: item.type || "进展",
        title: item.title || "项目进展",
        content: item.content || "",
        date: item.createdAt,
        actor: item.actor || ownerFallback,
        stageName: projectStageName(stages, item.stageId),
      });
      return;
    }

    const rollback = item.action === "rollback";
    const completion = !rollback && projectCompleted && !stageIdKey(item.toStageId);
    records.push({
      id: `transition-${item.id}`,
      recordType: "transition",
      kind: rollback ? "rollback" : "advance",
      actionLabel: rollback ? "回退" : completion ? "完成" : "推进",
      dateLabel: rollback ? "回退时间" : completion ? "完成时间" : "推进时间",
      actorLabel: rollback ? "回退人" : completion ? "完成人" : "推进人",
      date: transitionDisplayDate(item),
      actor: item.actor || ownerFallback,
      fromStage: projectStageName(stages, item.fromStageId, "上一节点"),
      toStage: completion
        ? "项目完成"
        : projectStageName(stages, item.toStageId, rollback ? "目标节点" : "下一节点"),
      reason: item.reason || "",
    });
    if (completion) {
      records.push({
        id: `completion-${item.id}`,
        recordType: "completion",
        kind: "completion",
        title: "项目完成",
        date: transitionDisplayDate(item),
      });
    }
  });

  return records;
}
