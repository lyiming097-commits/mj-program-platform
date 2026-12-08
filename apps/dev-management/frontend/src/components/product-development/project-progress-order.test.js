import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  buildProjectProgressRecords,
  buildProjectTransitionTiming,
  formatProjectProgressTime,
  orderProjectProgressItems,
} from "./project-progress-order.js";

const component = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");

function stageIds(items) {
  return items.filter((item) => item.type === "stage").map((item) => item.stage.id);
}

function itemLabels(items) {
  return items.map((entry) => {
    if (entry.type === "stage") return `stage:${entry.stage.id}:${entry.state}`;
    return `${entry.type}:${entry.item.id}`;
  });
}

function stages(count) {
  return Array.from({ length: count }, (_value, index) => ({
    id: index + 1,
    sequenceNo: index + 1,
    name: `节点 ${index + 1}`,
  }));
}

test("projects without transition history keep the canonical stage sequence", () => {
  const unorderedStages = stages(5).reverse();
  const items = orderProjectProgressItems({
    stages: unorderedStages,
    currentStageId: 3,
    currentStageIndex: 2,
  });

  assert.deepEqual(stageIds(items), [1, 2, 3, 4, 5]);
  assert.deepEqual(itemLabels(items), [
    "stage:1:complete",
    "stage:2:complete",
    "stage:3:current",
    "stage:4:pending",
    "stage:5:pending",
  ]);
});

test("rollback appends the transition and a new target stage occurrence", () => {
  const items = orderProjectProgressItems({
    stages: stages(5),
    currentStageId: 3,
    currentStageIndex: 2,
    transitions: [
      { id: "1-2", action: "advance", fromStageId: 1, toStageId: 2, createdAt: "2026-09-16T09:00:00Z" },
      { id: "2-3", action: "advance", fromStageId: 2, toStageId: 3, createdAt: "2026-09-16T10:00:00Z" },
      { id: "3-4", action: "advance", fromStageId: 3, toStageId: 4, createdAt: "2026-09-16T11:00:00Z" },
      { id: "4-3", action: "rollback", fromStageId: 4, toStageId: 3, createdAt: "2026-09-16T12:00:00Z" },
    ],
  });

  assert.deepEqual(itemLabels(items), [
    "stage:1:complete",
    "transition:1-2",
    "stage:2:complete",
    "transition:2-3",
    "stage:3:complete",
    "transition:3-4",
    "stage:4:rollback",
    "transition:4-3",
    "stage:3:current",
    "stage:4:pending",
    "stage:5:pending",
  ]);
});

test("repeated rollback and advance records remain in chronological execution order", () => {
  const items = orderProjectProgressItems({
    stages: stages(5),
    currentStageId: 4,
    currentStageIndex: 3,
    transitions: [
      { id: "4-3", action: "rollback", fromStageId: 4, toStageId: 3, createdAt: "2026-09-16T12:00:00Z" },
      { id: "1-2", action: "advance", fromStageId: 1, toStageId: 2, createdAt: "2026-09-16T09:00:00Z" },
      { id: "3-4-again", action: "advance", fromStageId: 3, toStageId: 4, createdAt: "2026-09-16T14:00:00Z" },
      { id: "3-4", action: "advance", fromStageId: 3, toStageId: 4, createdAt: "2026-09-16T11:00:00Z" },
      { id: "2-3", action: "advance", fromStageId: 2, toStageId: 3, createdAt: "2026-09-16T10:00:00Z" },
    ],
    progressLogs: [
      { id: "at-four", stageId: 4, createdAt: "2026-09-16T11:30:00Z" },
      { id: "after-rollback", stageId: null, createdAt: "2026-09-16T13:00:00Z" },
    ],
  });

  assert.deepEqual(itemLabels(items), [
    "stage:1:complete",
    "transition:1-2",
    "stage:2:complete",
    "transition:2-3",
    "stage:3:complete",
    "transition:3-4",
    "stage:4:rollback",
    "log:at-four",
    "transition:4-3",
    "stage:3:complete",
    "log:after-rollback",
    "transition:3-4-again",
    "stage:4:current",
    "stage:5:pending",
  ]);
});

test("incomplete history preserves earlier stage snapshots before replaying known transitions", () => {
  const items = orderProjectProgressItems({
    stages: stages(5),
    currentStageId: 4,
    currentStageIndex: 3,
    transitions: [
      { id: "3-4", action: "advance", fromStageId: 3, toStageId: 4, createdAt: "2026-09-16T11:00:00Z" },
    ],
  });

  assert.deepEqual(itemLabels(items), [
    "stage:1:complete",
    "stage:2:complete",
    "stage:3:complete",
    "transition:3-4",
    "stage:4:current",
    "stage:5:pending",
  ]);
});

test("logs without transition history stay with their stages in ascending time order", () => {
  const items = orderProjectProgressItems({
    stages: stages(2),
    currentStageId: 1,
    progressLogs: [
      { id: "newer", stageId: 1, createdAt: "2026-09-16T10:00:00Z" },
      { id: "older", stageId: 1, createdAt: "2026-09-15T10:00:00Z" },
      { id: "unassigned", stageId: null, createdAt: "2026-09-14T10:00:00Z" },
    ],
  });

  assert.deepEqual(itemLabels(items), [
    "stage:1:current",
    "log:older",
    "log:newer",
    "stage:2:pending",
    "log:unassigned",
  ]);
});

test("events use ascending timestamps and keep invalid or equal timestamps stable", () => {
  const items = orderProjectProgressItems({
    stages: stages(2),
    currentStageId: 2,
    transitions: [
      { id: "valid", action: "advance", fromStageId: 1, toStageId: 2, createdAt: "2026-09-15T10:00:00Z" },
      { id: "invalid-one", action: "advance", fromStageId: 98, toStageId: 99, createdAt: "not-a-date" },
      { id: "invalid-two", action: "advance", fromStageId: 98, toStageId: 99, createdAt: "" },
    ],
  });

  assert.deepEqual(items.filter((item) => item.type === "transition").map((item) => item.item.id), [
    "valid",
    "invalid-one",
    "invalid-two",
  ]);
  assert.deepEqual(stageIds(items), [1, 2]);
  assert.equal(items.find((item) => item.type === "stage" && item.stage.id === 2)?.state, "current");
});

test("completed projects do not append a current or future stage after their final transition", () => {
  const items = orderProjectProgressItems({
    stages: stages(2),
    currentStageId: 2,
    currentStageIndex: 1,
    projectCompleted: true,
    transitions: [
      { id: "1-2", action: "advance", fromStageId: 1, toStageId: 2, createdAt: "2026-09-15T10:00:00Z" },
      { id: "finish", action: "advance", fromStageId: 2, toStageId: null, createdAt: "2026-09-16T10:00:00Z" },
    ],
  });

  assert.deepEqual(itemLabels(items), [
    "stage:1:complete",
    "transition:1-2",
    "stage:2:complete",
    "transition:finish",
  ]);
});

test("project progress projection keeps occurred stages and hides future stages", () => {
  const records = buildProjectProgressRecords({
    status: "开发中",
    owner: "项目负责人",
    currentStageId: 2,
    stageIndex: 1,
    stages: [
      { id: 1, sequenceNo: 1, name: "需求确认", owner: "张三", plannedDue: "2026-09-18", actualEnd: "2026-09-17" },
      { id: 2, sequenceNo: 2, name: "方案设计", owner: "李四", plannedDue: "2026-09-22", actualEnd: "" },
      { id: 3, sequenceNo: 3, name: "样机制作", owner: "王五", plannedDue: "2026-09-30", actualEnd: "" },
    ],
  }, { completedStatuses: ["已完成"] });

  assert.deepEqual(records.map((record) => `${record.recordType}:${record.sequence || ""}`), [
    "stage:01",
    "stage:02",
  ]);
  assert.deepEqual(records[0], {
    id: "stage-1-1",
    recordType: "stage",
    kind: "complete",
    sequence: "01",
    title: "需求确认",
    statusLabel: "已完成",
    statusTone: "done",
    owner: "张三",
    plannedDate: "2026-09-18",
    actualDate: "2026-09-17",
  });
  assert.equal(records[1].statusLabel, "进行中");
  assert.equal(records.some((record) => record.title === "样机制作"), false);
});

test("project progress timestamps display Shanghai calendar dates without minutes", () => {
  assert.equal(formatProjectProgressTime("2026-09-18T09:03:44+00:00"), "2026-09-18");
  assert.equal(formatProjectProgressTime("2026-09-18T16:30:00Z"), "2026-09-19");
  assert.equal(formatProjectProgressTime("2026-09-18T14:30:00-04:00"), "2026-09-19");
  assert.equal(formatProjectProgressTime("2026-09-19T00:30:00+08:00"), "2026-09-19");
  assert.equal(formatProjectProgressTime("2026-09-19T00:30:00"), "2026-09-19");
  assert.equal(formatProjectProgressTime("2026-09-19 00:30:00"), "2026-09-19");
  assert.equal(formatProjectProgressTime("2026-9-6"), "2026-09-06");
  assert.equal(formatProjectProgressTime(new Date(2026, 8, 19)), "2026-09-19");
  for (const value of ["not-a-date", "2026-02-30", "2026-02-30T12:30:00Z", "", "  ", null, new Date(NaN)]) {
    assert.equal(formatProjectProgressTime(value), "未记录时间");
  }
});

test("project progress timeline uses semantic records and the Shanghai date formatter", () => {
  assert.match(component, /<ol[^>]*class="pd-progress-timeline"[^>]*aria-label="项目进展时间线"/);
  assert.match(component, /record\.recordType === 'stage'/);
  assert.match(component, /record\.recordType === 'transition'/);
  assert.match(component, /record\.recordType === 'log'/);
  assert.match(component, /:aria-label="`\$\{record\.fromStage\}到\$\{record\.toStage\}的\$\{record\.actionLabel\}记录`"/);
  assert.match(component, /class="pd-progress-transition-arrow"[^>]*><ArrowDown/);
  assert.doesNotMatch(component, /<div class="pd-progress-rail"/);
  assert.doesNotMatch(component, /\{\{ record\.fromStage \}\} → \{\{ record\.toStage \}\}/);
  assert.match(component, /节点负责人/);
  assert.match(component, /计划完成日期/);
  assert.match(component, /实际完成日期/);
  assert.match(component, /记录日期/);
  assert.match(component, /formatProjectProgressTime\(record\.date\)/);
  assert.doesNotMatch(component, /class="pd-progress-time"/);
  assert.match(component, /function formatStageDate\(date\) \{[^}]*getMonth\(\)/);
  assert.match(component, /\.pd-progress-timeline \{ --pd-progress-content-width: 560px; --pd-progress-entry-gap: 14px;/);
  assert.match(component, /\.pd-progress-stage-card \{[^}]*width: min\(var\(--pd-progress-content-width\), 100%\)[^}]*grid-template-columns: 52px minmax\(0, 1fr\)[^}]*margin-inline: auto[^}]*padding: 12px/);
  assert.match(component, /\.pd-progress-log-card \{[^}]*width: min\(var\(--pd-progress-content-width\), 100%\)[^}]*margin-inline: auto[^}]*padding: 12px/);
  assert.match(component, /\.pd-progress-transition \{[^}]*width: min\(var\(--pd-progress-content-width\), 100%\)[^}]*grid-template-columns: minmax\(0, 1fr\) 28px minmax\(0, 1fr\)[^}]*margin-inline: auto/);
  assert.match(component, /\.pd-progress-entry \{[^}]*padding-bottom: var\(--pd-progress-entry-gap\)/);
  assert.match(component, /\.pd-progress-transition-arrow \{[^}]*position: relative[^}]*grid-column: 2/);
  assert.match(component, /\.pd-progress-transition-arrow::before \{[^}]*top: calc\(0px - var\(--pd-progress-entry-gap\)\)[^}]*bottom: -4px[^}]*background: currentColor/);
  assert.match(component, /\.pd-progress-transition-arrow > svg \{[^}]*bottom: calc\(-4px - var\(--pd-progress-entry-gap\)\)/);
  assert.match(component, /\.pd-progress-transition-info \{[^}]*grid-column: 3/);
  assert.match(component, /\.pd-progress-completion \{[^}]*width: min\(var\(--pd-progress-content-width\), 100%\)[^}]*grid-template-columns: minmax\(0, 1fr\) 28px minmax\(0, 1fr\)/);

  assert.equal(formatProjectProgressTime(new Date(2026, 8, 6)), "2026-09-06");
  assert.equal(formatProjectProgressTime(""), "未记录时间");
});

test("rollback reason uses the same metadata rows as rollback time and actor", () => {
  const transitionMarkup = component.match(
    /<section v-else-if="record\.recordType === 'transition'"[\s\S]*?<\/section>/,
  )?.[0] || "";

  assert.match(
    transitionMarkup,
    /<dl class="pd-progress-transition-meta">[\s\S]*record\.dateLabel[\s\S]*record\.actorLabel[\s\S]*<div v-if="record\.reason"><dt>回退原因<\/dt><dd>\{\{ record\.reason \}\}<\/dd><\/div>[\s\S]*<\/dl>/,
  );
  assert.match(
    component,
    /\.pd-progress-stage-meta dd,\s*\.pd-progress-transition-meta dd,\s*\.pd-progress-log-meta dd \{[^}]*overflow-wrap: anywhere/,
  );
  assert.doesNotMatch(component, /pd-progress-reason/);
});

test("manual progress records keep type, title, content, actor, stage and timestamp", () => {
  const records = buildProjectProgressRecords({
    status: "开发中",
    owner: "项目负责人",
    currentStageId: 1,
    stageIndex: 0,
    stages: [{ id: 1, sequenceNo: 1, name: "方案设计" }],
    progressLogs: [{
      id: 8,
      stageId: 1,
      type: "风险",
      title: "关键器件延期",
      content: "预计影响样机交付时间。",
      actor: "王工",
      createdAt: "2026-09-18T16:30:00Z",
    }],
  });

  const log = records.find((record) => record.recordType === "log");
  assert.deepEqual(log, {
    id: "log-8",
    recordType: "log",
    kind: "risk",
    typeLabel: "风险",
    title: "关键器件延期",
    content: "预计影响样机交付时间。",
    date: "2026-09-18T16:30:00Z",
    actor: "王工",
    stageName: "方案设计",
  });
  assert.equal(formatProjectProgressTime(log.date), "2026-09-19");
});

test("rollback records remain between repeated stage occurrences", () => {
  const records = buildProjectProgressRecords({
    status: "开发中",
    currentStageId: 2,
    stageIndex: 1,
    stages: stages(3),
    transitions: [
      { id: "1-2", action: "advance", fromStageId: 1, toStageId: 2, actor: "张三", actualDate: "2026-09-10", createdAt: "2026-09-10T08:00:00Z" },
      { id: "2-3", action: "advance", fromStageId: 2, toStageId: 3, actor: "李四", actualDate: "2026-09-11", createdAt: "2026-09-11T08:00:00Z" },
      { id: "3-2", action: "rollback", fromStageId: 3, toStageId: 2, actor: "王五", actualDate: "2026-09-12", createdAt: "2026-09-12T08:00:00Z", reason: "验收未通过" },
    ],
  });

  assert.deepEqual(records.map((record) => (
    record.recordType === "stage"
      ? `stage:${record.sequence}:${record.statusLabel}`
      : `${record.recordType}:${record.actionLabel}`
  )), [
    "stage:01:已完成",
    "transition:推进",
    "stage:02:已完成",
    "transition:推进",
    "stage:03:已回退",
    "transition:回退",
    "stage:02:进行中",
  ]);
  const rollback = records.find((record) => record.kind === "rollback" && record.recordType === "transition");
  assert.equal(rollback.date, "2026-09-12");
  assert.equal(rollback.actor, "王五");
  assert.equal(rollback.reason, "验收未通过");
});

test("completed projects end with a completion transition and endpoint", () => {
  const records = buildProjectProgressRecords({
    status: "已完成",
    owner: "项目负责人",
    currentStageId: 2,
    stageIndex: 1,
    stages: stages(2),
    transitions: [
      { id: "1-2", action: "advance", fromStageId: 1, toStageId: 2, actor: "张三", actualDate: "2026-09-15", createdAt: "2026-09-15T08:00:00Z" },
      { id: "finish", action: "advance", fromStageId: 2, toStageId: null, actor: "李四", actualDate: "2026-09-16", createdAt: "2026-09-16T08:00:00Z" },
    ],
  }, { completedStatuses: ["已完成"] });

  assert.deepEqual(records.slice(-2).map((record) => record.recordType), ["transition", "completion"]);
  assert.deepEqual(records.at(-2), {
    id: "transition-finish",
    recordType: "transition",
    kind: "advance",
    actionLabel: "完成",
    dateLabel: "完成时间",
    actorLabel: "完成人",
    date: "2026-09-16",
    actor: "李四",
    fromStage: "节点 2",
    toStage: "项目完成",
    reason: "",
  });
  assert.deepEqual(records.at(-1), {
    id: "completion-finish",
    recordType: "completion",
    kind: "completion",
    title: "项目完成",
    date: "2026-09-16",
  });
});

test("events displayed on the same Shanghai date retain full-timestamp order", () => {
  const items = orderProjectProgressItems({
    stages: stages(2),
    currentStageId: 2,
    transitions: [
      { id: "advance", action: "advance", fromStageId: 1, toStageId: 2, createdAt: "2026-09-18T17:30:00Z" },
    ],
    progressLogs: [
      { id: "after", stageId: 2, createdAt: "2026-09-18T18:30:00Z" },
      { id: "before", stageId: 1, createdAt: "2026-09-18T16:30:00Z" },
    ],
  });

  assert.deepEqual(itemLabels(items), [
    "stage:1:complete",
    "log:before",
    "transition:advance",
    "stage:2:current",
    "log:after",
  ]);
  assert.deepEqual(items.filter((item) => item.type !== "stage").map((item) => formatProjectProgressTime(item.time)), [
    "2026-09-19", "2026-09-19", "2026-09-19",
  ]);
});

test("advance records expose only a date-only advance time", () => {
  assert.deepEqual(buildProjectTransitionTiming({
    action: "advance",
    actualDate: "2026-9-6",
    createdAt: "2026-09-17T10:20:00Z",
    plannedDate: "2026-09-20",
  }, "2026-09-21"), {
    time: "2026-09-06",
    meta: [{ label: "推进时间", value: "2026-09-06" }],
  });

  assert.deepEqual(buildProjectTransitionTiming({
    action: "advance",
    actualDate: "",
    createdAt: "2026-09-18T23:59:00Z",
  }), {
    time: "2026-09-19",
    meta: [{ label: "推进时间", value: "2026-09-19" }],
  });
});

test("rollback records retain their existing planned and rollback times", () => {
  const timing = buildProjectTransitionTiming({
    action: "rollback",
    actualDate: "2026-09-16",
    createdAt: "2026-09-16T10:20:00Z",
    plannedDate: "",
  }, "2026-09-20");
  assert.deepEqual(timing, {
    time: "2026-09-16T10:20:00Z",
    meta: [
      { label: "计划完成", value: "2026-09-20" },
      { label: "回退时间", value: "2026-09-16" },
    ],
  });
  assert.equal(formatProjectProgressTime(timing.time), "2026-09-16");
  assert.deepEqual(timing.meta.map((item) => formatProjectProgressTime(item.value)), ["2026-09-20", "2026-09-16"]);
});
