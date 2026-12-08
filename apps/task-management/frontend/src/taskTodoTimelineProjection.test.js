import assert from "node:assert/strict";
import test from "node:test";

import { buildTaskTodoTimelineProjection, applyTodoTimelineMutation, todoTimelineStateForDate } from "./taskTodoTimelineProjection.js";

test("collection grouping preserves original identity and explicit references", () => {
  const task = { id: "owned", personalWorkOwnerId: "me", createdByUserId: "me", assigneeUserId: "",
    originalTodoCategoryId: "original", workflowStage: "processing" };
  for (const collectionMode of ["all", "outgoing"]) {
    const projection = buildTaskTodoTimelineProjection([task], "2026-11-03", {
      currentUserId: "me", activeMonth: "2026-11", collectionMode, fullTree: true, fullTreeDate: "2026-11-03",
      versions: [{ effectiveDate: "0001-01-01", sharedTree: true, taskCategories: [], taskPlacements: [], categories: [
        { id: "original", name: "本体", contentTaskId: "owned", displayType: "task", isOriginal: true },
        { id: "reference", name: "引用", contentTaskId: "owned", displayType: "task", isOriginal: false },
      ] }],
    });
    const entries = projection.taskInstances.filter((entry) => entry.effectiveDate === "2026-11-03"
      && (collectionMode === "all" ? !entry.incomingEntry : entry.outgoingEntry));
    assert.equal(entries.find((entry) => entry.timelineNodeId === "original").isOriginal, true, collectionMode);
    assert.equal(entries.find((entry) => entry.timelineNodeId === "reference").isReference, true, collectionMode);
  }
});

test("long work uses the complete planned interval instead of sparse reminder days", () => {
  const task = { id: "long", planningHorizon: "long", workflowStage: "processing",
    createdAt: "2026-10-01T08:00:00Z", planningHorizonChangedAt: "2026-10-10T08:00:00Z",
    startDate: "2026-10-01", estimatedCompletionDate: "2026-12-01" };
  const projection = buildTaskTodoTimelineProjection([task], "2026-11-15");
  const visible = ["2026-10-01", "2026-10-10", "2026-10-11", "2026-10-12", "2026-10-22",
    "2026-11-01", "2026-11-11", "2026-11-15", "2026-11-21", "2026-11-24", "2026-11-26",
    "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01", "2026-12-02"]
    .filter((day) => findDay(projection, day).taskCount);
  assert.deepEqual(visible, ["2026-10-01", "2026-10-10", "2026-10-11", "2026-10-12", "2026-10-22",
    "2026-11-01", "2026-11-11", "2026-11-15", "2026-11-21", "2026-11-24", "2026-11-26",
    "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01"]);
  assert.deepEqual(projection.entries.map((entry) => [entry.id, entry.effectiveDate]), [["long", "2026-11-15"]]);
  assert.equal(projection.taskCount, 1, "multiple dates still represent one task");
});

test("long tasks retain planned dates after completion and stop only the dynamic today position", () => {
  const undated = { id: "undated", planningHorizon: "long", workflowStage: "processing",
    createdAt: "2026-10-31T17:30:00Z", startDate: "2026-11-02" };
  const beforeStart = buildTaskTodoTimelineProjection([undated], "2026-11-01", { activeMonth: "2026-11" });
  assert.equal(findDay(beforeStart, "2026-11-01").taskCount, 0, "creation alone does not create a date position");
  const running = buildTaskTodoTimelineProjection([undated], "2026-11-04", { activeMonth: "2026-11" });
  assert.equal(findDay(running, "2026-11-03").taskCount, 0);
  assert.equal(findDay(running, "2026-11-04").taskCount, 1);
  for (const workflowStage of ["completed", "terminated"]) {
    const ended = buildTaskTodoTimelineProjection([{ ...undated, workflowStage,
      timelineEndDate: "2026-11-03" }], "2026-11-04", { activeMonth: "2026-11" });
    assert.equal(findDay(ended, "2026-11-03").taskCount, 1);
    assert.equal(findDay(ended, "2026-11-04").taskCount, 0);
  }
  const finishedWithDue = buildTaskTodoTimelineProjection([{ ...undated, estimatedCompletionDate: "2026-12-01",
    workflowStage: "completed", timelineEndDate: "2026-11-23" }], "2026-11-25");
  assert.equal(findDay(finishedWithDue, "2026-11-21").taskCount, 1);
  assert.equal(findDay(finishedWithDue, "2026-11-23").taskCount, 1);
  assert.equal(findDay(finishedWithDue, "2026-11-24").taskCount, 1);
  assert.equal(findDay(finishedWithDue, "2026-12-01").taskCount, 1);
  const missingEndDate = buildTaskTodoTimelineProjection([{ ...undated, estimatedCompletionDate: "2026-12-01",
    workflowStage: "completed" }], "2026-11-25", { activeMonth: "2026-11" });
  assert.equal(findDay(missingEndDate, "2026-11-26").taskCount, 1);
});

test("future long tasks use plan dates, not creation or label-change events; carrying is unchanged", () => {
  const task = { id: "future", planningHorizon: "long", workflowStage: "processing",
    createdAt: "2026-11-01T08:00:00Z", planningHorizonChangedAt: "2026-11-02T08:00:00Z",
    estimatedCompletionSetAt: "2026-11-03T08:00:00Z", startDate: "2026-11-10", estimatedCompletionDate: "2026-11-20" };
  const projection = buildTaskTodoTimelineProjection([task], "2026-11-03", { activeMonth: "2026-11" });
  for (const date of ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-09"]) assert.equal(findDay(projection, date).taskCount, 0, date);
  for (const date of ["2026-11-10", "2026-11-11", "2026-11-20"]) assert.equal(findDay(projection, date).taskCount, 1, date);
  const carried = buildTaskTodoTimelineProjection([{ id: "parent", startDate: "2026-11-03", workflowStage: "processing" }, task],
    "2026-11-03", { activeMonth: "2026-11", versions: [{ effectiveDate: "0001-01-01", sharedTree: true,
      categories: [], taskCategories: [], taskPlacements: [{ taskId: "future", parentTaskId: "parent" }] }] });
  assert.deepEqual(findDay(carried, "2026-11-03").visibleTaskIds.sort(), ["future", "parent"], "carrying still includes unstarted children");
});

test("overdue long work appears on real today until ended, without storing dynamic history or populating future days", () => {
  const task = { id: "late", planningHorizon: "long", workflowStage: "processing",
    startDate: "2026-10-01", createdAt: "2026-10-01T08:00:00Z", estimatedCompletionDate: "2026-11-01" };
  for (const today of ["2026-11-03", "2026-11-04"]) {
    const projection = buildTaskTodoTimelineProjection([task], today, { activeMonth: "2026-11" });
    assert.equal(findDay(projection, today).taskCount, 1);
    assert.deepEqual(projection.entries.map((entry) => entry.effectiveDate), [today]);
    for (const date of ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"].filter((date) => date !== today)) {
      assert.equal(findDay(projection, date).taskCount, 0, `${date} when today is ${today}`);
    }
  }
  for (const workflowStage of ["completed", "terminated"]) {
    const projection = buildTaskTodoTimelineProjection([{ ...task, workflowStage, timelineEndDate: "2026-11-04" }],
      "2026-11-05", { activeMonth: "2026-11" });
    assert.equal(findDay(projection, "2026-11-04").taskCount, 1);
    assert.equal(findDay(projection, "2026-11-05").taskCount, 0);
  }
});

test("creation, label changes, deadline-fill and countdown milestones never create extra dates", () => {
  const task = { id: "filled", planningHorizon: "long", workflowStage: "processing", startDate: "",
    createdAt: "2026-10-31T17:30:00Z", planningHorizonChangedAt: "2026-11-02T17:30:00Z",
    estimatedCompletionSetAt: "2026-11-03T17:30:00Z", estimatedCompletionDate: "2026-11-30" };
  const projection = buildTaskTodoTimelineProjection([task], "2026-11-05", { activeMonth: "2026-11" });
  for (const date of ["2026-11-05", "2026-11-30"]) assert.equal(findDay(projection, date).taskCount, 1, date);
  for (const date of ["2026-11-01", "2026-11-03", "2026-11-04", "2026-11-10", "2026-11-20",
    "2026-11-23", "2026-11-25", "2026-11-27", "2026-11-28", "2026-11-29"]) {
    assert.equal(findDay(projection, date).taskCount, 0, date);
  }
});

test("changing an ended task to long does not create a reminder after its end date", () => {
  const projection = buildTaskTodoTimelineProjection([{
    id: "ended", planningHorizon: "long", workflowStage: "completed",
    createdAt: "2026-10-01T08:00:00Z", planningHorizonChangedAt: "2026-11-01T08:00:00Z",
    startDate: "2026-10-01", estimatedCompletionDate: "2026-10-20", timelineEndDate: "2026-10-20",
  }], "2026-11-01");
  assert.equal(findDay(projection, "2026-10-20").taskCount, 1);
  assert.equal(findDay(projection, "2026-11-01").taskCount, 0);
});

test("changing horizon never changes active dates, including terminal and undated work", () => {
  for (const [startDate, estimatedCompletionDate] of [["", ""], ["2026-11-14", ""],
    ["", "2026-11-30"], ["2026-11-14", "2026-11-16"], ["2026-11-20", "2026-11-30"]]) {
    for (const workflowStage of ["processing", "pending_confirmation", "completed", "terminated"]) {
      const task = { id: "same", startDate, estimatedCompletionDate, workflowStage,
        timelineEndDate: "2026-11-18", createdAt: "2026-11-01T08:00:00Z",
        planningHorizonChangedAt: "2026-11-02T08:00:00Z", estimatedCompletionSetAt: "2026-11-03T08:00:00Z" };
      const dates = (planningHorizon) => {
        const projection = buildTaskTodoTimelineProjection([{ ...task, planningHorizon }], "2026-11-15", { activeMonth: "2026-11" });
        return Array.from({ length: 30 }, (_, n) => `2026-11-${String(n + 1).padStart(2, "0")}`)
          .filter((day) => findDay(projection, day).taskCount);
      };
      assert.deepEqual(dates("long"), dates("short"), JSON.stringify(task));
    }
  }
});

test("work assigned only to others appears in its creator's daily view only on creation day", () => {
  const outgoing = (id, planningHorizon) => ({ id, createdBy: "me", personalWorkOwnerId: "me",
    createdAt: "2026-10-19T16:30:00Z", assignees: [{ userId: "other" }],
    planningHorizon, workflowStage: "processing", startDate: "2026-10-20",
    estimatedCompletionDate: "2026-10-25" });
  const short = outgoing("short", "short");
  const long = outgoing("long", "long");
  const undatedLong = { ...outgoing("undated-long", "long"), estimatedCompletionDate: "" };
  const shared = { id: "shared", createdBy: "me", createdAt: short.createdAt,
    personalWorkOwnerId: "me", assignees: [{ userId: "me" }, { userId: "other" }], workflowStage: "processing",
    startDate: "2026-10-20", estimatedCompletionDate: "2026-10-25" };
  const options = { currentUserId: "me", activeMonth: "2026-10", versions: [{
    effectiveDate: "0001-01-01", sharedTree: true, categories: [],
    taskPlacements: [short, long, undatedLong, shared].map((task) => ({ taskId: task.id })),
  }] };
  const projection = buildTaskTodoTimelineProjection([short, long, undatedLong, shared], "2026-10-21", options);
  assert.deepEqual(findDay(projection, "2026-10-20").visibleTaskIds.sort(),
    ["long", "shared", "short", "undated-long"]);
  assert.deepEqual(findDay(projection, "2026-10-21").visibleTaskIds, ["shared"]);
  assert.deepEqual(findDay(projection, "2026-10-25").visibleTaskIds, ["shared"]);
  const fullTree = buildTaskTodoTimelineProjection([short, long, undatedLong, shared], "2026-10-21",
    { ...options, fullTree: true, fullTreeDate: "2026-10-21" });
  assert.deepEqual(findDay(fullTree, "2026-10-21").visibleTaskIds.sort(),
    ["long", "shared", "short", "undated-long"], "the complete tree is not date-filtered");
  assert.deepEqual(buildTaskTodoTimelineProjection([short], "2026-10-21",
    { ...options, currentUserId: "other" }).entries.map((entry) => entry.id), ["short"],
  "the recipient keeps the normal daily rule");
  const completed = buildTaskTodoTimelineProjection([{ ...short, workflowStage: "completed",
    timelineEndDate: "2026-10-22" }], "2026-10-23", options);
  assert.equal(findDay(completed, "2026-10-22").taskCount, 0,
    "the creator does not receive another date on completion");
});

test("unassigned creator work actively appears only on its Shanghai creation day", () => {
  const options = { currentUserId: "me", masterTree: true, activeMonth: "2026-11", versions: [{
    effectiveDate: "0001-01-01", sharedTree: true, categories: [], taskPlacements: [{ taskId: "new" }],
  }] };
  for (const planningHorizon of ["short", "long"]) {
    for (const [startDate, estimatedCompletionDate] of [["", ""], ["2026-11-03", ""],
      ["", "2026-11-06"], ["2026-11-03", "2026-11-06"], ["2026-11-05", "2026-11-06"]]) {
      for (const workflowStage of ["processing", "pending_confirmation", "completed", "terminated"]) {
        const task = { id: "new", createdByUserId: "me", assignees: [], assigneeUserId: "",
          sourceScope: "company", createdAt: "2026-11-02T16:30:00Z", startDate, estimatedCompletionDate,
          planningHorizon, workflowStage, timelineEndDate: "2026-11-05" };
        for (const today of ["2026-11-03", "2026-11-04"]) {
          const projection = buildTaskTodoTimelineProjection([task], today, options);
          const days = ["02", "03", "04", "05", "06"].filter((day) => findDay(projection, `2026-11-${day}`).taskCount);
          assert.deepEqual(days, ["03"], JSON.stringify({ task, today }));
        }
      }
    }
  }
});

test("assigning creator work to oneself restores normal dates without removing it from collections", () => {
  const task = { id: "new", createdByUserId: "me", createdAt: "2026-11-03T04:00:00Z",
    assignees: [], assigneeUserId: "", startDate: "2026-11-03", workflowStage: "processing" };
  const options = { currentUserId: "me", masterTree: true, activeMonth: "2026-11", versions: [{
    effectiveDate: "0001-01-01", sharedTree: true, categories: [], taskPlacements: [{ taskId: "new" }],
  }] };
  const tomorrow = (row, extra = {}) => findDay(buildTaskTodoTimelineProjection([row], "2026-11-04",
    { ...options, ...extra }), "2026-11-04").taskCount;
  assert.equal(tomorrow(task), 0);
  for (const collectionMode of ["master", "all", "outgoing"]) {
    assert.equal(tomorrow(task, { fullTree: true, fullTreeDate: "2026-11-04", collectionMode }), 1);
  }
  for (const responsible of [{ assigneeUserId: "me" }, { assigneeUserIds: ["me"] },
    { assignees: [{ userId: "me" }] }]) assert.equal(tomorrow({ ...task, ...responsible }), 1);
  assert.equal(tomorrow({ ...task, assignees: [{ userId: "other" }] }), 0);
  assert.equal(tomorrow({ ...task, createdByUserId: "other", assigneeUserId: "me" }), 1);
  assert.equal(tomorrow({ ...task, personalWorkOwnerId: "me", assigneeUserId: "me" }), 1,
    "calendar creation defaults to self and keeps today's unfinished position");
});

test("unassigned parents and descendants may be carried, but unrelated siblings remain hidden", () => {
  const unassigned = (id) => ({ id, createdByUserId: "me", assigneeUserId: "", assignees: [],
    createdAt: "2026-11-03T04:00:00Z", startDate: "2026-11-03", workflowStage: "processing" });
  const tasks = [unassigned("parent"), unassigned("sibling"), unassigned("child"),
    { ...unassigned("active"), assigneeUserId: "me" }];
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-11-04", {
    currentUserId: "me", masterTree: true, activeMonth: "2026-11", versions: [{
      effectiveDate: "0001-01-01", sharedTree: true, categories: [], taskPlacements: [
        { taskId: "parent" }, { taskId: "sibling", parentTaskId: "parent" },
        { taskId: "active", parentTaskId: "parent" }, { taskId: "child", parentTaskId: "active" },
      ],
    }],
  });
  assert.deepEqual(findDay(projection, "2026-11-04").visibleTaskIds.sort(), ["active", "child", "parent"]);
});

test("an outgoing parent returns only as the path of an active child, not as a carried sibling", () => {
  const outgoing = (id, extra = {}) => ({ id, createdBy: "me", personalWorkOwnerId: "me",
    createdAt: "2026-10-20T02:00:00Z", assignees: [{ userId: "other" }],
    workflowStage: "processing", startDate: "2026-10-20", ...extra });
  const tasks = [outgoing("parent"), outgoing("sibling"), {
    id: "child", createdBy: "me", personalWorkOwnerId: "me", assigneeUserId: "me",
    workflowStage: "completed", startDate: "2026-10-21", timelineEndDate: "2026-10-21",
  }];
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-10-22", {
    currentUserId: "me", activeMonth: "2026-10", versions: [{ effectiveDate: "0001-01-01",
      sharedTree: true, categories: [], taskPlacements: [
        { taskId: "parent" }, { taskId: "sibling", parentTaskId: "parent" },
        { taskId: "child", parentTaskId: "parent" },
      ] }],
  });
  assert.deepEqual(findDay(projection, "2026-10-21").visibleTaskIds.sort(), ["child", "parent"]);
  assert.equal(findDay(projection, "2026-10-22").taskCount, 0);
});

test("restarting long work removes prior-round creation and reminder positions", () => {
  const projection = buildTaskTodoTimelineProjection([{
    id: "restarted", planningHorizon: "long", workflowStage: "processing",
    createdAt: "2026-10-01T08:00:00Z", planningHorizonChangedAt: "2026-10-01T08:00:00Z",
    startDate: "2026-11-01", estimatedCompletionDate: "2026-12-01", timelinePeriods: [
      { startDate: "2026-10-01", estimatedCompletionDate: "2026-10-20", endDate: "2026-10-10",
        workflowStage: "completed", supersededDate: "2026-11-01" },
      { startDate: "2026-11-01", estimatedCompletionDate: "2026-12-01", workflowStage: "processing" },
    ],
  }], "2026-11-01", { activeMonth: "2026-11" });
  assert.equal(findDay(projection, "2026-10-01").taskCount, 0);
  assert.equal(findDay(projection, "2026-10-20").taskCount, 0);
  assert.equal(findDay(projection, "2026-11-01").taskCount, 1);
  assert.equal(findDay(projection, "2026-11-11").taskCount, 1);
});

test("14-16 planned, 18 finished: only 14, 15, 16 and 18 remain after the dynamic 17th disappears", () => {
  const task = { id: "a", startDate: "2026-10-14", estimatedCompletionDate: "2026-10-16", workflowStage: "processing" };
  const days = (today, extra = {}) => {
    const projection = buildTaskTodoTimelineProjection([{ ...task, ...extra }], today, { activeMonth: "2026-10" });
    return Array.from({ length: 7 }, (_, i) => i + 13).filter((day) => findDay(projection, `2026-10-${day}`).taskCount);
  };
  assert.deepEqual(days("2026-10-17"), [14, 15, 16, 17]);
  for (const workflowStage of ["completed", "terminated"]) {
    for (const today of ["2026-10-18", "2026-10-19"]) {
      assert.deepEqual(days(today, { workflowStage, timelineEndDate: "2026-10-18" }), [14, 15, 16, 18]);
    }
  }
});

test("undated and no-start future-estimated work appear today even in the lightweight month index", () => {
  const tasks = [{ id: "none", workflowStage: "processing" },
    { id: "estimate", estimatedCompletionDate: "2026-11-01", workflowStage: "processing" },
    { id: "future", startDate: "2026-11-01", workflowStage: "processing" }];
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-10-18", { activeMonth: "2026-11" });
  assert.deepEqual(findDay(projection, "2026-10-18").entries.map((row) => row.id), ["none", "estimate"]);
  assert.equal(findDay(projection, "2026-10-18").rolledForwardCount, 0);
  assert.deepEqual(findDay(projection, "2026-11-01").entries.map((row) => row.id), ["estimate", "future"]);
});

test("ending date with no planned dates keeps its historical year navigable", () => {
  for (const workflowStage of ["completed", "terminated"]) {
    const projection = buildTaskTodoTimelineProjection([{ id: "a", workflowStage, timelineEndDate: "2025-12-31" }],
      "2026-10-18", { activeMonth: "2025-12" });
    assert.deepEqual(projection.years.map((year) => year.year), [2025, 2026]);
    assert.equal(findDay(projection, "2025-12-31").taskCount, 1);
    assert.equal(findDay(projection, "2026-10-18").taskCount, 0);
  }
});

test("planned range persists while only the overdue occurrence rolls, then freezes on completion", () => {
  const task = { id: "a", content: "周二到周三", workflowStage: "processing",
    startDate: "2026-10-13", estimatedCompletionDate: "2026-10-14" };
  const visibleDates = (today, extra = {}) => {
    const projection = buildTaskTodoTimelineProjection([{ ...task, ...extra }], today, { activeMonth: "2026-10" });
    return Array.from({ length: 7 }, (_, i) => `2026-10-${i + 12}`)
      .filter((day) => findDay(projection, day).taskCount);
  };
  assert.deepEqual(visibleDates("2026-10-12"), ["2026-10-13", "2026-10-14"]);
  assert.deepEqual(visibleDates("2026-10-15"), ["2026-10-13", "2026-10-14", "2026-10-15"]);
  assert.deepEqual(visibleDates("2026-10-16"), ["2026-10-13", "2026-10-14", "2026-10-16"]);
  for (const workflowStage of ["completed", "terminated"]) {
    assert.deepEqual(visibleDates("2026-10-18", { workflowStage, timelineEndDate: "2026-10-16" }),
      ["2026-10-13", "2026-10-14", "2026-10-16"]);
  }
});

test("single planned dates, unfinished today and terminal dates are independent of creation time", () => {
  for (const dates of [{ startDate: "2026-10-15" }, { estimatedCompletionDate: "2026-10-15" }, {}]) {
    for (const workflowStage of ["processing", "pending_confirmation", "completed", "terminated"]) {
      const dated = Boolean(dates.startDate || dates.estimatedCompletionDate);
      for (const today of ["2026-10-14", "2026-10-18"]) {
        const projection = buildTaskTodoTimelineProjection([{ id: "a", content: "日期边界", ...dates,
          createdAt: "2026-10-12T08:00:00Z", timelineEndDate: "2026-10-17", workflowStage }], today,
        { activeMonth: "2026-10" });
        const visible = Array.from({ length: 8 }, (_, i) => `2026-10-${i + 12}`)
          .filter((day) => findDay(projection, day).taskCount);
        const terminal = ["completed", "terminated"].includes(workflowStage);
        const expected = dated ? ["2026-10-15"] : [];
        if (terminal) expected.push("2026-10-17");
        else if (!dates.startDate || today >= dates.startDate) expected.push(today);
        assert.deepEqual(visible, [...new Set(expected)].sort());
      }
    }
  }
});

test("server execution history does not create positions before the current execution", () => {
  const projection = buildTaskTodoTimelineProjection([{ id: "a", content: "重启任务", workflowStage: "processing",
    startDate: "2026-10-09", timelinePeriods: [
      { startDate: "2026-10-05", estimatedCompletionDate: "2026-10-06", endDate: "2026-10-07", workflowStage: "completed" },
      { startDate: "2026-10-09", estimatedCompletionDate: "", endDate: "", workflowStage: "processing" },
    ] }], "2026-10-12", { activeMonth: "2026-10" });
  const dayString = (day) => `2026-10-${String(day).padStart(2, "0")}`;
  assert.deepEqual(Array.from({ length: 10 }, (_, i) => i + 4).filter((day) => findDay(projection, dayString(day)).taskCount),
    [9, 12]);
  assert.equal(findDay(projection, "2026-10-05").taskCount, 0);
  assert.equal(findDay(projection, "2026-10-09").entries[0].workflowState, "processing");
});

test("restarting during the old planned interval removes both earlier and obsolete future dates", () => {
  for (const archivedStage of ["completed", "terminated"]) {
    for (const boundary of [{}, { supersededDate: "2026-10-14" }]) {
      const task = { id: "693", content: "二手服务器购买", workflowStage: "processing",
        startDate: "2026-10-14", estimatedCompletionDate: null, timelinePeriods: [
          { startDate: "2026-10-12", estimatedCompletionDate: "2026-10-16", endDate: "2026-10-14",
            workflowStage: archivedStage, ...boundary },
          { startDate: "2026-10-14", estimatedCompletionDate: "", endDate: "", workflowStage: "processing" },
        ] };
      const projection = buildTaskTodoTimelineProjection([task], "2026-10-14", { activeMonth: "2026-10" });
      assert.equal(findDay(projection, "2026-10-13").taskCount, 0);
      assert.equal(findDay(projection, "2026-10-14").entries[0].workflowState, "processing");
      assert.equal(findDay(projection, "2026-10-15").taskCount, 0);
      assert.equal(findDay(projection, "2026-10-16").taskCount, 0);
      const tomorrow = buildTaskTodoTimelineProjection([task], "2026-10-15", { activeMonth: "2026-10" });
      assert.equal(findDay(tomorrow, "2026-10-15").entries[0].workflowState, "processing");
    }
  }
});

test("restart boundaries survive rescheduling, missing current dates and repeated restarts", () => {
  const histories = [
    { startDate: "2026-10-05", estimatedCompletionDate: "2026-10-20", endDate: "2026-10-06",
      workflowStage: "completed", supersededDate: "2026-10-09" },
    { startDate: "2026-10-09", estimatedCompletionDate: "2026-10-25", endDate: "2026-10-10",
      workflowStage: "terminated", supersededDate: "2026-10-12" },
  ];
  for (const startDate of ["2026-10-17", ""]) {
    const projection = buildTaskTodoTimelineProjection([{ id: "a", workflowStage: "processing", startDate,
      timelinePeriods: [...histories, { startDate, estimatedCompletionDate: "", workflowStage: "processing" }] }],
    "2026-10-14", { activeMonth: "2026-10" });
    assert.equal(findDay(projection, "2026-10-08").taskCount, 0);
    assert.equal(findDay(projection, "2026-10-09").taskCount, 0);
    for (const day of [12, 13, 14, 15, 16, 18, 25]) {
      assert.equal(findDay(projection, `2026-10-${day}`).taskCount, !startDate && day === 14 ? 1 : 0);
    }
    assert.equal(findDay(projection, "2026-10-17").taskCount, startDate ? 1 : 0);
  }
});

test("each selected month materializes its planned range including complete cross-month weeks", () => {
  const task = { id: "a", startDate: "2026-12-30", estimatedCompletionDate: "2027-01-03", workflowStage: "processing" };
  for (const activeMonth of ["2026-12", "2027-01"]) {
    const projection = buildTaskTodoTimelineProjection([task], "2027-01-06", { activeMonth });
    const days = projection.years.flatMap((year) => year.months).find((month) => month.key === activeMonth)
      .weeks.flatMap((week) => week.days);
    assert.deepEqual(days.filter((day) => day.taskCount).map((day) => day.date), activeMonth === "2026-12"
      ? ["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03"]
      : ["2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03", "2027-01-06"]);
  }
});

test("historical mutation and its following boundary apply atomically and survive reload", () => {
  const old = { effectiveDate: "2026-10-01", version: 1, categories: [{ id: "1", name: "原安排" }],
    taskPlacements: [{ taskId: "a", categoryId: "1" }], taskCategories: [] };
  const options = { versions: [old] };
  const response = { timelineVersion: { effectiveDate: "2026-10-10", version: 2,
    categories: [{ id: "1", name: "旧日调整" }], taskPlacements: [{ taskId: "a", inDay: true }], taskCategories: [],
    preservedVersions: [{ ...old, effectiveDate: "2026-10-11" }] } };
  const changed = applyTodoTimelineMutation(options, response, "2026-10-12");
  assert.equal(changed.todoCategories[0].name, "原安排");
  const reload = JSON.parse(JSON.stringify({ versions: changed.todoTimelineVersions, today: "2026-10-12" }));
  assert.equal(todoTimelineStateForDate(reload, "2026-10-10").categories[0].name, "旧日调整");
  for (const day of ["2026-10-11", "2026-10-12", "2026-12-31"]) {
    assert.equal(todoTimelineStateForDate(reload, day).categories[0].name, "原安排");
    assert.equal(todoTimelineStateForDate(reload, day).taskPlacements[0].categoryId, "1");
  }
});

test("a future label conversion stays a label until start and shares children across live dates", () => {
  const task = { id: "a", content: "共享标题", originUserId: "me", personalWorkOwnerId: "me", startDate: "2026-10-14", workflowState: "processing" };
  const options = { currentUserId: "me", activeMonth: "2026-10", versions: [
    { effectiveDate: "2026-10-11", categories: [{ id: "1", name: "之前的标签" }], taskPlacements: [] },
    { effectiveDate: "2026-10-12", categories: [
      { id: "1", name: "共享标题", contentTaskId: "a", displayType: "task", labelBeforeStart: true },
      { id: "2", name: "新下级", parentId: "1" },
    ], taskPlacements: [{ taskId: "a", hidden: true }] },
  ] };
  const result = buildTaskTodoTimelineProjection([task], "2026-10-12", options);
  assert.equal(findDay(result, "2026-10-11").categories[0].name, "之前的标签");
  assert.equal(findDay(result, "2026-10-11").categories[0].children.length, 0);
  for (const day of ["2026-10-12", "2026-10-13"]) {
    const label = findDay(result, day).categories[0];
    assert.equal(label.name, "共享标题");
    assert.equal(label.taskEntry, undefined);
    assert.equal(label.children[0].name, "新下级");
    assert.equal(findDay(result, day).taskCount, 0);
  }
  for (const day of ["2026-10-14"]) {
    const node = findDay(result, day).categories[0];
    assert.equal(node.taskEntry.task, task);
    assert.equal(node.children[0].name, "新下级");
    assert.equal(findDay(result, day).taskCount, 1);
  }
  assert.equal(findDay(result, "2026-10-15").taskCount, 0);
});

test("materialized references keep distinct children while sharing task content and workflow", () => {
  const task = { id: "1", content: "共享任务", startDate: "2026-10-12", originUserId: "me", personalWorkOwnerId: "me", workflowState: "processing" };
  const child = { ...task, id: "2", content: "子任务" };
  const versions = [{ effectiveDate: "2026-10-12", categories: [
    { id: "10", name: "引用一", contentTaskId: "1", displayType: "task" },
    { id: "20", name: "引用二", contentTaskId: "1", displayType: "task" },
    { id: "30", name: "独立下级标签", parentId: "20" },
  ], taskPlacements: [{ taskId: "2", categoryId: "10" }] }];
  const result = buildTaskTodoTimelineProjection([task, child], "2026-10-12", { versions, currentUserId: "me" });
  const day = findDay(result, "2026-10-12");
  const a = day.categories.find((row) => row.id === "10");
  const b = day.categories.find((row) => row.id === "20");
  assert.equal(a.taskEntry.task, b.taskEntry.task);
  assert.notEqual(a.taskEntry.instanceId, b.taskEntry.instanceId);
  assert.equal(a.entries[0].id, "2");
  assert.equal(b.entries.length, 0);
  assert.equal(b.children[0].id, "30");
  assert.equal(day.rootEntries[0].id, "1", "the original position remains");
});

test("personal work counts references per dated tree without counting hidden or ordinary tree locations", () => {
  const task = { id: "1", content: "相同标题", personalWorkOwnerId: "me", startDate: "2026-10-11",
    estimatedCompletionDate: "2026-11-01",
    workflowState: "processing", locationCount: 9, nodeIds: ["company", "department", "custom"] };
  const independent = { ...task, id: "2" };
  const options = { currentUserId: "me", activeMonth: "2026-10", versions: [
    { effectiveDate: "2026-10-11", categories: [], taskPlacements: [] },
    { effectiveDate: "2026-10-12", categories: [
      { id: "10", name: task.content, contentTaskId: "1", displayType: "task" },
      { id: "20", name: task.content, contentTaskId: "1", displayType: "task" },
    ], taskPlacements: [{ taskId: "1", hidden: true }] },
  ] };
  const projection = buildTaskTodoTimelineProjection([task, independent], "2026-10-12", options);
  assert.equal(findDay(projection, "2026-10-11").taskCount, 2);
  for (const date of ["2026-10-12", "2026-10-13", "2026-11-01"]) {
    const instances = projection.taskInstances.filter((entry) => entry.monthKey === "2026-10" && entry.effectiveDate === date);
    const shared = instances.filter((entry) => entry.id === "1");
    assert.ok(shared.length);
    assert.ok(shared.every((entry) => entry.timelineLocationCount === 2));
    assert.equal(instances.find((entry) => entry.id === "2").timelineLocationCount, 1,
      "independent tasks with the same title are not references");
  }
  const day = findDay(projection, "2026-10-12");
  assert.deepEqual(day.categories.filter((row) => row.taskEntry).map((row) => row.taskEntry.timelineLocationCount), [2, 2]);
  assert.equal(task.locationCount, 9, "the shared task's ordinary location count remains unchanged");
  assert.equal(task.timelineLocationCount, undefined);

  // The same day can be included in two months' complete weeks. Each tree
  // still has two positions; calendar projections must not be added together.
  const allMonths = buildTaskTodoTimelineProjection([task], "2026-10-12", { ...options, activeMonth: "" });
  const boundary = allMonths.taskInstances.filter((entry) => entry.effectiveDate === "2026-11-01");
  assert.equal(new Set(boundary.map((entry) => entry.monthKey)).size, 2);
  assert.ok(boundary.every((entry) => entry.timelineLocationCount === 2));
});

test("personal work includes the incoming entry and keeps completed-day reference counts", () => {
  const task = { id: "1", content: "部门任务", originScope: "department", originDepartmentId: "76",
    originDepartmentName: "产品部", assigneeUserId: "me", startDate: "2026-10-11",
    workflowState: "completed", timelineEndDate: "2026-10-12", locationCount: 8 };
  const projection = buildTaskTodoTimelineProjection([task], "2026-10-12", {
    currentUserId: "me", activeMonth: "2026-10", versions: [
      { effectiveDate: "2026-10-11", categories: [], taskPlacements: [] },
      { effectiveDate: "2026-10-12", categories: [{ id: "10", name: "日志" }],
        taskPlacements: [{ taskId: "1", categoryId: "10", retainInOther: true }] },
    ],
  });
  const instances = (date) => projection.taskInstances.filter((entry) => entry.monthKey === "2026-10" && entry.effectiveDate === date);
  assert.equal(instances("2026-10-11").length, 1, "the original planned date remains visible");
  const current = instances("2026-10-12");
  assert.deepEqual(current.map((entry) => entry.timelineLocationCount), [2, 2]);
  assert.equal(current.filter((entry) => entry.incomingEntry).length, 1);
  assert.equal(instances("2026-10-13").length, 0);
});

test("converted labels preserve content and hidden automatic positions remain hidden after mutations", () => {
  const task = { id: "1", content: "最新名称", originUserId: "me", personalWorkOwnerId: "me", startDate: "2026-10-12", workflowState: "processing" };
  const options = { currentUserId: "me", versions: [{ effectiveDate: "2026-10-12", categories: [
    { id: "10", name: "旧名称", contentTaskId: "1", displayType: "label" },
  ], taskPlacements: [{ taskId: "1", hidden: true }] }] };
  const result = buildTaskTodoTimelineProjection([task], "2026-10-12", options);
  assert.equal(findDay(result, "2026-10-12").rootEntries.length, 0);
  assert.equal(findDay(result, "2026-10-12").taskCount, 0);
  assert.equal(findDay(result, "2026-10-13").categories[0].name, "最新名称");
  const changed = applyTodoTimelineMutation(options, { timelineVersion: {
    effectiveDate: "2026-10-12", categories: options.versions[0].categories, version: 2 },
    placementChanges: [{ taskId: "1", hidden: true, sortOrder: 0 }] }, "2026-10-12");
  assert.equal(changed.todoTimelineVersions[0].taskPlacements[0].hidden, true);
});

test("copied occurrences follow rollover and completion while independent labels remain", () => {
  const task = { id: "1", content: "安排", originUserId: "me", startDate: "2026-10-12", workflowState: "processing" };
  const options = { currentUserId: "me", retainHistory: true, activeMonth: "2026-10", versions: [{
    effectiveDate: "2026-10-12", categories: [{ id: "10", name: "安排", contentTaskId: "1", displayType: "task" }],
    taskPlacements: [{ taskId: "1", hidden: true }],
  }] };
  let result = buildTaskTodoTimelineProjection([task], "2026-10-13", options);
  assert.equal(findDay(result, "2026-10-12").categories.some((row) => row.taskEntry), true);
  assert.equal(findDay(result, "2026-10-13").categories[0].taskEntry.id, "1");
  task.workflowState = "completed";
  task.timelineEndDate = "2026-10-13";
  result = buildTaskTodoTimelineProjection([task], "2026-10-14", options);
  assert.equal(findDay(result, "2026-10-13").categories[0].taskEntry.id, "1");
  assert.equal(findDay(result, "2026-10-14").categories.some((row) => row.taskEntry), false);
});

test("dated task parents are independent of canonical parents and retain mixed children", () => {
  const tasks = [{ id: "a", parentId: "", startDate: "2026-10-09", workflowState: "processing" },
    { id: "b", parentId: "a", startDate: "2026-10-09", workflowState: "processing" }];
  const versions = [{ effectiveDate: "2026-10-09", version: 2,
    categories: [{ id: "1", name: "任务下的标签", parentTaskId: "a", sortOrder: 2 },
      { id: "2", name: "其他下的标签", parentOther: true }], taskCategories: [],
    taskPlacements: [{ taskId: "a", parentTaskId: "b", categoryId: "", sortOrder: 1 },
      { taskId: "b", parentTaskId: "", categoryId: "", sortOrder: 0 }] }];
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-10-09", { versions });
  const other = findDay(projection, "2026-10-09").categories.find((node) => node.uncategorized);
  assert.equal(other.entries[0].id, "b");
  assert.equal(other.entries[0].entries[0].id, "a");
  assert.equal(other.entries[0].entries[0].categories[0].id, "1");
  assert.equal(other.children[0].id, "2");
  assert.equal(other.taskCount, 2);
  assert.equal(tasks[1].parentId, "a");
});

test("moving a private subtree preserves earlier and later versions without mutating input", () => {
  const options = { versions: [
    { effectiveDate: "2026-10-08", version: 1, categories: [], taskCategories: [],
      taskPlacements: [{ taskId: "a", parentTaskId: "", categoryId: "", sortOrder: 0 }] },
    { effectiveDate: "2026-10-12", version: 9, categories: [], taskCategories: [],
      taskPlacements: [{ taskId: "b", parentTaskId: "a", categoryId: "", sortOrder: 0 }] },
  ] };
  const result = applyTodoTimelineMutation(options, { timelineVersion: {
    effectiveDate: "2026-10-09", version: 2, categories: [],
  }, placementChanges: [{ taskId: "a", parentTaskId: "b", categoryId: "", sortOrder: 3 }] }, "2026-10-09");
  const state = (day) => todoTimelineStateForDate({ versions: result.todoTimelineVersions }, day);
  assert.equal(state("2026-10-08").taskPlacements[0].parentTaskId, "");
  assert.equal(state("2026-10-10").taskPlacements[0].parentTaskId, "b");
  assert.equal(state("2026-10-12").taskPlacements[0].parentTaskId, "a");
  assert.equal(state("2026-10-10").version, 2);
  assert.equal(options.versions[0].taskPlacements[0].parentTaskId, "");
});

test("unfinished work retains planned history and only rolls to the actual current day", () => {
  const versions = [{ effectiveDate: "2026-10-08", categories: [{ id: "1", name: "昨日分组" }], taskCategories: [],
    taskPlacements: [{ taskId: "a", categoryId: "1", parentTaskId: "" }] },
  { effectiveDate: "2026-10-09", categories: [{ id: "1", name: "今天分组" }], taskCategories: [],
    taskPlacements: [{ taskId: "a", categoryId: "", parentTaskId: "" }] }];
  const task = { id: "a", content: "共享标题", startDate: "2026-10-08", workflowState: "processing" };
  const projection = buildTaskTodoTimelineProjection([task], "2026-10-09", { versions, retainHistory: true, activeMonth: "2026-10" });
  assert.equal(findDay(projection, "2026-10-08").taskCount, 1);
  assert.equal(findDay(projection, "2026-10-08").categories[0].name, "昨日分组");
  assert.equal(findDay(projection, "2026-10-08").categories[0].entries[0].task, task);
  assert.equal(findDay(projection, "2026-10-09").categories.at(-1).entries[0].task, task);
  assert.equal(findDay(projection, "2026-10-10").taskCount, 0);
});

test("completed tasks retain planned dates and their final day without carrying forward", () => {
  const task = { id: "done", startDate: "2026-10-07", timelineEndDate: "2026-10-08", workflowState: "completed" };
  const projection = buildTaskTodoTimelineProjection([task], "2026-10-10", { retainHistory: true, activeMonth: "2026-10" });
  assert.equal(projection.taskCount, 0);
  assert.deepEqual(projection.taskInstances.map((entry) => entry.effectiveDate), ["2026-10-07", "2026-10-08"]);
  assert.equal(findDay(projection, "2026-10-09").taskCount, 0);
  assert.equal(findDay(projection, "2026-10-10").taskCount, 0);
});

test("rollover preserves fixed dates across weeks, months and years without altering labels", () => {
  for (const [previous, today] of [["2026-10-12", "2026-10-13"], ["2026-10-18", "2026-10-19"],
    ["2026-10-31", "2026-11-01"], ["2026-12-31", "2027-01-01"]]) {
    const tasks = ["processing", "pending_confirmation"].map((workflowStage) => ({
      id: workflowStage, content: workflowStage, personalWorkOwnerId: "me", startDate: previous,
      workflowStage, timelinePeriods: [{ startDate: previous, endDate: "", workflowStage }],
    }));
    const options = { currentUserId: "me", versions: [{ effectiveDate: previous, categories: [
      { id: "1", name: "日常安排" },
      { id: "2", name: "任务下面的标签", parentTaskId: "processing" },
    ], taskPlacements: [{ taskId: "processing", categoryId: "1" }] }] };
    const original = JSON.stringify(options);
    const before = buildTaskTodoTimelineProjection(tasks, previous, options);
    assert.equal(findDay(before, previous).taskCount, 2);
    const after = buildTaskTodoTimelineProjection(tasks, today, options);
    const oldDay = findDay(after, previous);
    assert.equal(oldDay.taskCount, 2);
    assert.equal(oldDay.entries.length, 2);
    assert.deepEqual(oldDay.categories.filter((row) => !row.incomingRoot).map((row) => row.name),
      ["日常安排"]);
    assert.equal(findDay(after, today).taskCount, 2);
    assert.equal(findDay(after, today).categories[0].entries[0].categories[0].name, "任务下面的标签");
    assert.equal(JSON.stringify(options), original, "rollover never deletes saved structure or task data");
  }
});

test("finished tasks stay in their final day's placement and disappear only from subsequent days", () => {
  for (const [day, nextDay] of [["2026-10-10", "2026-10-11"], ["2026-10-31", "2026-11-01"], ["2026-12-31", "2027-01-01"]]) {
    const tasks = ["completed", "terminated"].map((workflowState) => ({ id: workflowState,
      startDate: "2026-10-01", workflowState, timelineEndDate: day }));
    const options = { retainHistory: true, activeMonth: day.slice(0, 7),
      categories: [{ id: "1", name: "工作日志" }], assignments: { completed: "1", terminated: "1" } };
    const current = buildTaskTodoTimelineProjection(tasks, day, options);
    assert.equal(current.taskCount, 2);
    assert.deepEqual(findDay(current, day).categories[0].entries.map((entry) => entry.id), ["completed", "terminated"]);
    assert.equal(findDay(current, nextDay)?.taskCount ?? 0, 0);
    const next = buildTaskTodoTimelineProjection(tasks, nextDay, options);
    assert.equal(next.taskCount, 0);
    assert.equal(findDay(next, nextDay).taskCount, 0);
    assert.deepEqual(findDay(next, day).categories[0].entries.map((entry) => entry.id), ["completed", "terminated"]);
  }
});

test("early completion keeps both the actual ending day and scheduled placement across calendar boundaries", () => {
  for (const [finished, planned, after] of [
    ["2026-10-12", "2026-10-16", "2026-10-17"],
    ["2026-10-30", "2026-11-01", "2026-11-02"],
    ["2026-12-31", "2027-01-01", "2027-01-02"],
  ]) {
    for (const workflowState of ["completed", "terminated"]) {
      const task = { id: "early", startDate: planned, timelineEndDate: finished, workflowState };
      const options = { retainHistory: true, activeMonth: planned.slice(0, 7), versions: [
        { effectiveDate: finished, categories: [{ id: "2", name: "共同安排标签" }],
          taskPlacements: [{ taskId: "early", categoryId: "2", parentTaskId: "", sortOrder: 3 }] },
      ] };
      for (const today of [finished, planned, after]) {
        const projection = buildTaskTodoTimelineProjection([task], today, options);
        const day = findDay(projection, planned);
        assert.equal(day.taskCount, 1, `task remains on ${planned} when today is ${today}`);
        assert.equal(day.categories[0].entries[0].task, task);
        assert.equal(day.categories[0].id, "2", "keeps the scheduled day's label and placement");
        assert.equal(day.categories[0].entries[0].sortOrder, 3);
        const finishedMonth = buildTaskTodoTimelineProjection([task], today, { ...options, activeMonth: finished.slice(0, 7) });
        assert.equal(findDay(finishedMonth, finished).taskCount, 1, "actual ending day is independent of the start date");
        assert.equal(findDay(projection, after).taskCount, 0, "finished work never rolls forward");
        assert.equal(task.timelineEndDate, finished, "actual completion date remains unchanged");
      }
      const restarted = buildTaskTodoTimelineProjection([{ ...task, startDate: after, workflowState: "processing",
        timelinePeriods: [
          { startDate: planned, endDate: planned, workflowStage: workflowState },
          { startDate: after, endDate: "", workflowStage: "processing" },
        ] }], after, options);
      assert.equal(findDay(restarted, planned).taskCount, 0);
      assert.equal(findDay(restarted, after).taskCount, 1, "restarted work resumes normal rollover");
    }
  }
});

test("legacy intervals remain readable and explicit future snapshots are respected", () => {
  const versions = [
    { effectiveDate: "0001-01-01", categories: [{ id: "1", name: "旧名称" }], taskCategories: [{ taskId: "a", categoryId: "1" }] },
    { effectiveDate: "2026-10-09", categories: [], taskCategories: [] },
    { effectiveDate: "2026-10-12", categories: [{ id: "1", name: "未来名称" }], taskCategories: [{ taskId: "a", categoryId: "1" }, { taskId: "b", categoryId: "1" }] },
  ];
  const tasks = [{ id: "a", startDate: "2026-10-08", workflowState: "processing" },
    { id: "b", startDate: "2026-10-12", workflowState: "processing" }];
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-10-09", { versions });
  assert.deepEqual(projection.years.map((year) => year.year), [2026]);
  assert.equal(findDay(projection, "2026-10-08").categories[0].name, "旧名称");
  assert.equal(findDay(projection, "2026-10-09").categories[0].name, "其他");
  assert.equal(findDay(projection, "2026-10-09").entries[0].id, "a");
  assert.equal(findDay(projection, "2026-10-12").categories[0].name, "未来名称");
  assert.deepEqual(findDay(projection, "2026-10-12").categories[0].entries.map((entry) => entry.id), ["b"]);
  assert.deepEqual(findDay(projection, "2026-10-10").categories.map((row) => row.name), findDay(projection, "2026-10-11").categories.map((row) => row.name));
  assert.notEqual(findDay(projection, "2026-10-08").categories, findDay(projection, "2026-10-10").categories);
  const later = buildTaskTodoTimelineProjection(tasks, "2026-10-12", { versions });
  assert.deepEqual(findDay(later, "2026-10-12").categories[0].entries.map((entry) => entry.id), ["a", "b"]);
});

test("applying dated mutations updates only their effective interval and visible assignments", () => {
  const options = { versions: [
    { effectiveDate: "0001-01-01", categories: [{ id: "1", name: "过去" }], taskCategories: [{ taskId: "a", categoryId: "1" }] },
    { effectiveDate: "2026-10-12", categories: [{ id: "1", name: "未来" }], taskCategories: [{ taskId: "a", categoryId: "1" }] },
  ] };
  const changed = applyTodoTimelineMutation(options, { timelineVersion: { effectiveDate: "2026-10-09", categories: [] } }, "2026-10-09");
  assert.deepEqual(changed.todoCategories, []);
  assert.deepEqual(changed.todoTaskCategories, []);
  assert.equal(options.versions.length, 2, "the previous workspace is not mutated");
  const state = (day) => todoTimelineStateForDate({ versions: changed.todoTimelineVersions }, day);
  assert.equal(state("2026-10-08").categories[0].name, "过去");
  assert.deepEqual(state("2026-10-11").taskCategories, []);
  assert.equal(state("2026-10-12").taskCategories[0].taskId, "a");
  const reassigned = applyTodoTimelineMutation(options, { taskId: "a", categoryId: "",
    timelineVersion: { effectiveDate: "2026-10-10", categories: [{ id: "1", name: "当前" }] } }, "2026-10-10");
  assert.deepEqual(reassigned.todoTaskCategories, []);
  assert.equal(reassigned.todoTimelineVersions.at(-1).taskCategories.length, 1);
});

test("reused empty-date templates do not mix tasks, renamed labels or another user's projection", () => {
  const categories = [{ id: "1", name: "同名标签" }, { id: "2", name: "同名标签", parentId: "1" }];
  const tasks = [
    { id: "a", startDate: "2026-10-09", workflowState: "processing" },
    { id: "b", startDate: "2026-10-10", workflowState: "processing" },
  ];
  const options = { categories, assignments: { a: "2", b: "2" } };
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-10-09", options);
  const today = findDay(projection, "2026-10-09");
  const tomorrow = findDay(projection, "2026-10-10");
  const empty = findDay(projection, "2026-10-08");
  assert.deepEqual(today.categories[0].children[0].entries.map((entry) => entry.id), ["a"]);
  assert.deepEqual(tomorrow.categories[0].children[0].entries.map((entry) => entry.id), ["b"]);
  assert.equal(empty.categories[0].taskCount, 0);
  assert.deepEqual(empty.categories[0].children[0].entries, []);
  categories[0].name = "新名称";
  const refreshed = buildTaskTodoTimelineProjection(tasks, "2026-10-09", options);
  assert.equal(findDay(refreshed, "2026-10-11").categories[0].name, "新名称");
  assert.equal(empty.categories[0].name, "同名标签");
  const otherUser = buildTaskTodoTimelineProjection([], "2026-10-09", { categories: [] });
  assert.deepEqual(findDay(otherUser, "2026-10-11").categories.map((item) => item.name), ["其他"]);
});

function findDay(projection, date) {
  for (const year of projection.years) {
    for (const month of year.months) {
      for (const week of month.weeks) {
        const day = week.days.find((item) => item.date === date);
        if (day && date.startsWith(month.key)) return day;
      }
    }
  }
  return null;
}

test("Other keeps shared task entries and mixed descendants with distinct visual identities", () => {
  const tasks = ["a", "b"].map((id) => ({ id, content: id, startDate: "2026-10-09", workflowState: "processing" }));
  const versions = [{ effectiveDate: "2026-10-09", version: 1,
    categories: [{ id: "1", name: "归类目标" }, { id: "2", name: "子标签", parentTaskId: "a" }],
    taskPlacements: [
      { taskId: "a", categoryId: "1", retainInOther: true, otherSortOrder: 3 },
      { taskId: "b", categoryId: "2", retainInOther: true, otherSortOrder: 4 },
    ] }];
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-10-09", { versions });
  const day = findDay(projection, "2026-10-09");
  const other = day.categories.find((row) => row.uncategorized);
  assert.deepEqual(other.entries.map((entry) => entry.id), ["a", "b"]);
  assert.equal(other.entries[0].task, day.categories[0].entries[0].task);
  assert.equal(other.entries[0].instanceId, "a:other:a");
  assert.equal(other.entries[0].categories[0].instanceId, "2:other:a");
  assert.equal(other.entries[0].categories[0].entries[0].instanceId, "b:other:a");
  assert.equal(other.entries[1].instanceId, "b:other:b");
  assert.equal(other.entries[0].otherReference, true);
  assert.equal(other.entries[0].categories[0].entries[0].otherReference, false);
  assert.equal(other.taskCount, 2, "overlapping references do not inflate counts");
  assert.equal(day.taskCount, 2);
  assert.equal(projection.taskCount, 2);
  assert.equal(new Set(projection.taskInstances.map((entry) => entry.instanceId || entry.id)).size, 5);
  tasks[0].content = "同步标题";
  assert.equal(other.entries[0].task.content, "同步标题");
});

test("returning to Other or losing a category produces just one entry", () => {
  const task = { id: "a", startDate: "2026-10-09", workflowState: "processing" };
  for (const categoryId of ["", "missing"]) {
    const projection = buildTaskTodoTimelineProjection([task], "2026-10-09", { versions: [{
      effectiveDate: "2026-10-09", categories: [], taskPlacements: [{ taskId: "a", categoryId, retainInOther: true }],
    }] });
    assert.equal(findDay(projection, "2026-10-09").categories[0].entries.length, 1);
    assert.equal(projection.taskInstances.filter((entry) => entry.effectiveDate === "2026-10-09").length, 1);
  }
});

test("retention survives mutation responses and date inheritance without appearing before the move", () => {
  const task = { id: "a", startDate: "2026-10-08", timelineEndDate: "2026-10-10", workflowState: "completed" };
  const changed = applyTodoTimelineMutation({ versions: [{ effectiveDate: "0001-01-01", categories: [], taskPlacements: [] }] }, {
    timelineVersion: { effectiveDate: "2026-10-09", version: 1, categories: [{ id: "1", name: "目标" }] },
    placementChanges: [{ taskId: "a", categoryId: "1", retainInOther: true, otherSortOrder: 2 }],
  }, "2026-10-09");
  const projection = buildTaskTodoTimelineProjection([task], "2026-10-11", {
    versions: changed.todoTimelineVersions, retainHistory: true, activeMonth: "2026-10",
  });
  const otherEntries = (date) => findDay(projection, date).categories.find((row) => row.uncategorized).entries;
  assert.equal(otherEntries("2026-10-08").length, 1);
  assert.equal(otherEntries("2026-10-08")[0].otherReference, undefined);
  assert.equal(otherEntries("2026-10-09").length, 0);
  assert.equal(otherEntries("2026-10-10")[0].otherReference, true);
  assert.equal(otherEntries("2026-10-11").length, 0, "completed tasks stop carrying forward in both places");
});

test("todo timeline first shows future work on its start date and carries unfinished work to today", () => {
  const projection = buildTaskTodoTimelineProjection([
    { id: "overdue", content: "已开始未完成", startDate: "2026-09-10", workflowState: "processing" },
    { id: "today", content: "今天开始", startDate: "2026-09-23", workflowState: "processing" },
    { id: "future", content: "未来开始", startDate: "2026-10-09", workflowState: "processing" },
  ], "2026-09-23");

  assert.equal(projection.taskCount, 3);
  assert.deepEqual(projection.entries.map((entry) => [entry.id, entry.effectiveDate]), [
    ["overdue", "2026-09-23"],
    ["today", "2026-09-23"],
    ["future", "2026-10-09"],
  ]);
  assert.equal(projection.entries[0].rolledForward, true);
  assert.deepEqual(projection.years[0].months.map((month) => month.key), [
    "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06",
    "2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12",
  ]);
  assert.deepEqual(findDay(projection, "2026-09-23").entries.map((entry) => entry.id), [
    "overdue", "today",
  ]);
});

test("an empty timeline retains the current full year without inventing historical years", () => {
  const projection = buildTaskTodoTimelineProjection([], "2026-10-08");
  assert.deepEqual(projection.years.map((year) => year.year), [2026]);
  assert.equal(projection.years[0].months.length, 12);
  assert.equal(findDay(projection, "2026-09-01").taskCount, 0);
  assert.equal(findDay(projection, "2026-10-08").current, true);
  assert.equal(findDay(projection, "2026-12-31").taskCount, 0);
});

test("recorded historical years remain navigable after completion or rollover without duplicating pending work", () => {
  const projection = buildTaskTodoTimelineProjection([
    { id: "carried", startDate: "2025-12-31", workflowState: "processing" },
    { id: "completed", startDate: "2024-02-29", workflowState: "completed" },
    { id: "undated-old", createdAt: "2025-06-01T00:00:00Z", workflowState: "terminated" },
    { id: "future", startDate: "2027-01-01", workflowState: "processing" },
  ], "2026-10-08");
  assert.deepEqual(projection.years.map((year) => year.year), [2024, 2025, 2026, 2027]);
  assert.ok(projection.years.every((year) => year.months.length === 12));
  assert.ok(findDay(projection, "2024-02-29"));
  assert.equal(findDay(projection, "2025-12-31").taskCount, 1);
  assert.deepEqual(findDay(projection, "2026-10-08").entries.map((entry) => entry.id), ["carried"]);
  assert.deepEqual(findDay(projection, "2027-01-01").entries.map((entry) => entry.id), ["future"]);
  assert.equal(projection.taskCount, 2);
  assert.deepEqual(projection.years.map((year) => year.taskCount), [1, 1, 1, 1]);
});

test("Sunday categories carry into Monday and later unassigned tasks stay in Other", () => {
  const projection = buildTaskTodoTimelineProjection([
    { id: "a", content: "客户回访", startDate: "2026-09-27", workflowState: "processing" },
    { id: "b", content: "整理资料", startDate: "2026-09-27", workflowState: "processing" },
    { id: "c", content: "下周新增任务", startDate: "2026-09-28", workflowState: "processing" },
  ], "2026-09-27", {
    categories: [
      { id: "2", name: "内部事项", sortOrder: 2 },
      { id: "1", name: "客户事项", sortOrder: 1 },
    ],
    assignments: [{ taskId: "a", categoryId: "1" }],
  });

  const currentDay = findDay(projection, "2026-09-27");
  const nextDay = findDay(projection, "2026-09-28");
  assert.deepEqual(currentDay.categories.map((category) => category.name), [
    "客户事项", "内部事项", "其他",
  ]);
  assert.deepEqual(nextDay.categories.map((category) => category.name), [
    "客户事项", "内部事项", "其他",
  ]);
  assert.deepEqual(currentDay.categories[0].entries.map((entry) => entry.id), ["a"]);
  assert.deepEqual(currentDay.categories[2].entries.map((entry) => entry.id), ["b"]);
  assert.deepEqual(nextDay.categories[2].entries.map((entry) => entry.id), ["c"]);
  assert.equal(currentDay.categories[1].taskCount, 0);
});

test("month weeks contain Monday through Sunday while terminal and duplicate tasks stay excluded", () => {
  const projection = buildTaskTodoTimelineProjection([
    { id: "active", content: "跨月任务", startDate: "2026-10-01", workflowState: "processing" },
    { id: "active", content: "重复位置", startDate: "2026-10-02", workflowState: "processing" },
    { id: "completed", content: "完成任务", startDate: "2026-09-20", workflowState: "completed" },
    { id: "terminated", content: "终止任务", startDate: "2026-09-20", workflowState: "terminated" },
  ], "2026-09-24");

  assert.equal(projection.taskCount, 1);
  const september = projection.years[0].months.find((month) => month.key === "2026-09");
  assert.equal(september.weeks[0].days.length, 7);
  assert.deepEqual(september.weeks[0].days.map((day) => day.label), [
    "星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日",
  ]);
  assert.equal(september.weeks[0].days[0].date, "2026-08-31");
  assert.equal(september.weeks.at(-1).days.at(-1).date, "2026-10-04");
  const adjacentDay = september.weeks.at(-1).days.find((day) => day.date === "2026-10-01");
  assert.deepEqual(adjacentDay.entries.map((entry) => entry.id), ["active"], "adjacent-month days can display scheduled work");
  assert.equal(september.taskCount, 2, "monthly totals retain the two terminal tasks' planned dates");
  assert.equal(projection.years[0].taskCount, 3, "complete week projections do not double count yearly totals");
  assert.deepEqual([...new Set(projection.taskInstances.map((entry) => entry.monthKey))], ["2026-09", "2026-10"]);
});

test("deleted categories send their tasks to Other while keeping remaining categories on every day", () => {
  const tasks = [
    { id: "carried", startDate: "2026-09-01", workflowState: "processing" },
    { id: "future", startDate: "2026-10-09", workflowState: "processing" },
  ];
  const projection = buildTaskTodoTimelineProjection(tasks, "2026-09-24", {
    categories: [{ id: "8", name: "保留标签", sortOrder: 1 }],
    assignments: [{ taskId: "carried", categoryId: "7" }, { taskId: "future", categoryId: "7" }],
  });
  assert.equal(projection.taskCount, 2);
  assert.deepEqual(findDay(projection, "2026-09-24").categories.at(-1).entries.map((entry) => entry.id), ["carried"]);
  assert.deepEqual(findDay(projection, "2026-10-09").categories.at(-1).entries.map((entry) => entry.id), ["future"]);
  for (const year of projection.years) {
    for (const month of year.months) {
      for (const week of month.weeks) {
        for (const day of week.days) assert.deepEqual(day.categories.map((category) => category.name), ["保留标签", "其他"]);
      }
    }
  }
});

test("same named labels keep independent hierarchy and task assignments by ID", () => {
  const projection = buildTaskTodoTimelineProjection([
    { id: "a", startDate: "2026-10-09", workflowState: "processing" },
    { id: "b", startDate: "2026-10-09", workflowState: "processing" },
  ], "2026-10-09", {
    categories: [
      { id: "1", name: "231", sortOrder: 0 },
      { id: "2", name: "231", sortOrder: 1 },
      { id: "3", name: "231", parentId: "1" },
    ],
    assignments: [{ taskId: "a", categoryId: "3" }, { taskId: "b", categoryId: "2" }],
  });
  const [first, second] = findDay(projection, "2026-10-09").categories;
  assert.equal(first.name, second.name);
  assert.notEqual(first.id, second.id);
  assert.equal(first.children[0].id, "3");
  assert.deepEqual(first.children[0].entries.map((entry) => entry.id), ["a"]);
  assert.deepEqual(second.entries.map((entry) => entry.id), ["b"]);
  assert.deepEqual(findDay(projection, "2026-10-10").categories.slice(0, 2).map((category) => category.id), ["1", "2"]);
});

test("nested text templates repeat on every date and tasks remain attached to their own category", () => {
  const projection = buildTaskTodoTimelineProjection([
    { id: "nested", startDate: "2026-09-01", workflowState: "processing" },
    { id: "direct", startDate: "2026-09-24", workflowState: "processing" },
  ], "2026-09-24", {
    categories: [
      { id: "7", name: "一级", parentId: "" },
      { id: "8", name: "二级", parentId: "7" },
      { id: "9", name: "三级", parentId: "8" },
      { id: "10", name: "二级同级", parentId: "7", sortOrder: 1 },
    ],
    assignments: [{ taskId: "nested", categoryId: "9" }, { taskId: "direct", categoryId: "7" }],
  });
  const today = findDay(projection, "2026-09-24");
  const tomorrow = findDay(projection, "2026-09-25");
  assert.deepEqual(today.categories.map((category) => category.name), ["一级", "其他"]);
  const root = today.categories[0];
  assert.deepEqual(root.children.map((category) => category.name), ["二级", "二级同级"]);
  assert.deepEqual(root.entries.map((entry) => entry.id), ["direct"]);
  assert.deepEqual(root.children[0].children[0].entries.map((entry) => entry.id), ["nested"]);
  assert.equal(root.taskCount, 2);
  assert.equal(root.children[0].taskCount, 1);
  assert.equal(projection.taskCount, 2, "ancestor totals do not duplicate tasks");
  assert.equal(tomorrow.categories[0].children[0].children[0].name, "三级");
  assert.equal(tomorrow.categories[0].taskCount, 0);
  assert.equal(tomorrow.categories.at(-1).children.length, 0, "Other stays a fixed leaf category");
});

test("task labels move forward with their task and support task-label-task paths without duplicated counts", () => {
  const projection = buildTaskTodoTimelineProjection([
    { id: "parent", startDate: "2026-09-10", workflowState: "processing" },
    { id: "child", startDate: "2026-09-10", workflowState: "processing" },
  ], "2026-09-24", {
    categories: [
      { id: "7", name: "根标签" },
      { id: "8", name: "任务下标签", parentTaskId: "parent" },
      { id: "9", name: "任务下标签的下级", parentId: "8" },
    ],
    assignments: [{ taskId: "parent", categoryId: "7" }, { taskId: "child", categoryId: "9" }],
  });
  const today = findDay(projection, "2026-09-24");
  assert.deepEqual(today.categories.map((category) => category.name), ["根标签", "其他"]);
  const parent = today.categories[0].entries[0];
  assert.equal(parent.id, "parent");
  assert.equal(parent.categories[0].name, "任务下标签");
  assert.equal(parent.categories[0].children[0].entries[0].id, "child");
  assert.equal(today.categories[0].taskCount, 2);
  assert.equal(parent.categories[0].taskCount, 1);
  assert.equal(projection.taskCount, 2);
  assert.equal(parent.rolledForward, true);
  assert.deepEqual(findDay(projection, "2026-09-25").categories.map((category) => category.name), [
    "根标签", "任务下标签", "其他",
  ]);
});

test("labels and active descendant tasks remain visible when their parent task is terminal or on another date", () => {
  for (const parent of [
    { id: "parent", startDate: "2026-09-10", workflowState: "completed" },
    { id: "parent", startDate: "2026-10-09", workflowState: "processing" },
  ]) {
    const projection = buildTaskTodoTimelineProjection([
      parent,
      { id: "child", startDate: "2026-09-10", workflowState: "processing" },
    ], "2026-09-24", {
      categories: [{ id: "8", name: "任务下标签", parentTaskId: "parent" }],
      assignments: [{ taskId: "child", categoryId: "8" }],
    });
    const today = findDay(projection, "2026-09-24");
    assert.equal(today.categories[0].name, "任务下标签");
    assert.equal(today.categories[0].entries[0].id, "child");
    assert.equal(today.taskCount, 1);
  }
});
