import assert from "node:assert/strict";
import test from "node:test";

import {
  buildTaskTimelineProjection,
  completeWeeksForMonth,
  isTaskNotStarted,
  taskTimelineEstimatedCompletionDate,
} from "./taskTimelineProjection.js";

const TODAY = "2026-09-18";

test("acceptance does not hide the date schedule of an unfinished task", () => {
  for (const acceptanceState of ["pending_acceptance", "unassigned"]) {
    const task = { workflowStage: "processing", acceptanceState };
    assert.equal(isTaskNotStarted(task, TODAY), true);
    assert.equal(isTaskNotStarted({ ...task, startDate: "2026-09-19" }, TODAY), true);
    assert.equal(isTaskNotStarted({ ...task, startDate: TODAY }, TODAY), false);
    assert.equal(isTaskNotStarted({ ...task, workflowStage: "completed" }, TODAY), false);
    assert.equal(isTaskNotStarted({ ...task, pendingAction: "terminate" }, TODAY), false);
  }
});

test("builds every full Monday-to-Sunday week intersecting the month", () => {
  const calendar = completeWeeksForMonth("2026-09");

  assert.equal(calendar.rangeStart, "2026-08-31");
  assert.equal(calendar.rangeEnd, "2026-10-04");
  assert.deepEqual(
    calendar.weeks.map(({ label, startDate, endDate }) => ({ label, startDate, endDate })),
    [
      { label: "第36周", startDate: "2026-08-31", endDate: "2026-09-06" },
      { label: "第37周", startDate: "2026-09-07", endDate: "2026-09-13" },
      { label: "第38周", startDate: "2026-09-14", endDate: "2026-09-20" },
      { label: "第39周", startDate: "2026-09-21", endDate: "2026-09-27" },
      { label: "第40周", startDate: "2026-09-28", endDate: "2026-10-04" },
    ],
  );
});

test("keeps future-start tasks in the fixed pool and projects every dated task into its week", () => {
  const pendingWithoutDate = {
    id: "1",
    workflowState: "processing",
    startDate: "2026-09-19",
    content: "无日期",
  };
  const pendingLater = {
    id: "2",
    workflowState: "processing",
    startDate: "2026-09-20",
    estimatedCompletionDate: "2026-09-21",
  };
  const processing = {
    id: "3",
    workflowState: "processing",
    startDate: TODAY,
    estimatedCompletionDate: "2026-09-08",
  };
  const processingWithoutDate = { id: "4", workflowState: "processing" };
  const pendingEarlier = {
    id: "5",
    workflowState: "processing",
    startDate: "2026-09-19",
    estimatedCompletionDate: "2026-09-03",
  };
  const spilloverBefore = { id: "6", workflowState: "completed", estimatedCompletionDate: "2026-08-31" };
  const spilloverAfter = { id: "7", workflowState: "terminated", estimatedCompletionDate: "2026-10-04" };

  const projection = buildTaskTimelineProjection([
    pendingWithoutDate,
    pendingLater,
    processing,
    processingWithoutDate,
    pendingEarlier,
    spilloverBefore,
    spilloverAfter,
  ], "2026-09", TODAY);

  assert.deepEqual(projection.notStarted.undatedTasks, [pendingWithoutDate, processingWithoutDate]);
  assert.deepEqual(projection.notStarted.datedTasks, [pendingEarlier, pendingLater]);
  assert.deepEqual(projection.notStarted.tasks, [pendingWithoutDate, processingWithoutDate, pendingEarlier, pendingLater]);
  assert.deepEqual(projection.unscheduledTasks, []);
  assert.deepEqual(projection.weeks[0].tasks, [spilloverBefore, pendingEarlier]);
  assert.deepEqual(projection.weeks[1].tasks, [processing]);
  assert.deepEqual(projection.weeks[3].tasks, [pendingLater]);
  assert.deepEqual(projection.weeks[4].tasks, [spilloverAfter]);
});

test("deduplicates by task id, preserves references, and uses stable source order for ties", () => {
  const first = {
    id: "shared",
    workflowState: "processing",
    startDate: "2026-09-19",
    estimatedCompletionDate: "2026-09-10",
  };
  const duplicate = { id: "shared", workflowState: "processing", estimatedCompletionDate: "2026-09-11" };
  const second = { id: "second", workflowState: "processing", estimatedCompletionDate: "2026-09-10" };
  const projection = buildTaskTimelineProjection([first, duplicate, second], "2026-09", TODAY);
  const week = projection.weeks.find(({ weekNumber }) => weekNumber === 37);

  assert.deepEqual(week.tasks, [first, second]);
  assert.strictEqual(week.tasks[0], first);
  assert.strictEqual(projection.notStarted.tasks[0], first);
  assert.equal(week.tasks.includes(duplicate), false);
});

test("accepts normalized and API-compatible fields while rejecting invalid calendar dates", () => {
  assert.equal(taskTimelineEstimatedCompletionDate({ estimated_completion_date: "2026-02-28" }), "2026-02-28");
  assert.equal(taskTimelineEstimatedCompletionDate({ estimatedCompletionDate: "2026-02-29" }), "");
  assert.equal(taskTimelineEstimatedCompletionDate({ due_date: "2026-02-28" }), "2026-02-28");
  assert.equal(isTaskNotStarted({
    workflow_stage: "processing",
    start_date: "2026-09-19",
  }, TODAY), true);
  assert.equal(isTaskNotStarted({
    workflowState: "processing",
    startDate: TODAY,
  }, TODAY), false);
  assert.equal(isTaskNotStarted({
    workflowState: "completion_pending",
    startDate: "2026-09-19",
  }, TODAY), false);
  assert.equal(isTaskNotStarted({
    workflowState: "completed",
    startDate: "2026-09-19",
  }, TODAY), false);
});

test("separates non-pending undated tasks without mutating the input", () => {
  const invalidDate = { id: "invalid", workflowState: "processing", estimatedCompletionDate: "not-a-date" };
  const noDate = { id: "none", workflowState: "completed" };
  const input = [invalidDate, noDate];
  const snapshot = JSON.stringify(input);
  const projection = buildTaskTimelineProjection(input, "2026-09", TODAY);

  assert.deepEqual(projection.notStarted.undatedTasks, [invalidDate]);
  assert.deepEqual(projection.unscheduledTasks, [noDate]);
  assert.equal(JSON.stringify(input), snapshot);
});

test("validates the requested month", () => {
  assert.throws(() => completeWeeksForMonth("2026/09"), /YYYY-MM/);
  assert.throws(() => completeWeeksForMonth("2026-13"), /valid calendar month/);
});

test("builds an unscheduled lane followed by complete week lanes", () => {
  const undatedPending = {
    id: "undated-pending",
    workflowState: "processing",
    startDate: "2026-09-19",
  };
  const undatedCompleted = { id: "undated-completed", workflow_state: "done" };
  const firstBoundary = { id: "first-boundary", workflowStage: "doing", estimatedCompletionDate: "2026-08-31" };
  const lastBoundary = { id: "last-boundary", status: "aborted", due_date: "2026-10-04" };
  const outsideBefore = { id: "outside-before", workflowState: "processing", estimatedCompletionDate: "2026-08-30" };
  const outsideAfter = { id: "outside-after", workflowState: "processing", estimatedCompletionDate: "2026-10-05" };

  const projection = buildTaskTimelineProjection([
    undatedPending,
    undatedCompleted,
    firstBoundary,
    lastBoundary,
    outsideBefore,
    outsideAfter,
  ], "2026-09", TODAY);

  assert.equal(projection.lanes.length, 6);
  assert.deepEqual(
    projection.lanes.map(({ key, type }) => ({ key, type })),
    [
      { key: "unscheduled", type: "unscheduled" },
      { key: "2026-08-31", type: "week" },
      { key: "2026-09-07", type: "week" },
      { key: "2026-09-14", type: "week" },
      { key: "2026-09-21", type: "week" },
      { key: "2026-09-28", type: "week" },
    ],
  );
  assert.deepEqual(projection.lanes[0].tasks, [undatedPending, undatedCompleted]);
  assert.deepEqual(projection.lanes[1].tasks, [firstBoundary]);
  assert.deepEqual(projection.lanes.at(-1).tasks, [lastBoundary]);
  assert.equal(projection.lanes.some(({ tasks }) => tasks.includes(outsideBefore)), false);
  assert.equal(projection.lanes.some(({ tasks }) => tasks.includes(outsideAfter)), false);
});

test("groups every lane into the fixed workflow stage order with API aliases", () => {
  const notStarted = {
    id: "not-started",
    workflowStage: "processing",
    startDate: "2026-09-19",
  };
  const processing = { id: "processing", workflowState: "in_progress", startDate: TODAY };
  const completionPending = { id: "completion", status: "pending_completion" };
  const completed = { id: "completed", workflow_state: "archived" };
  const abandon = {
    id: "abandon",
    workflowStage: "processing",
    has_pending_abandon_request: true,
  };
  const terminated = { id: "terminated", workflow_state: "aborted" };
  const intervention = { id: "intervention", workflowStage: "processing",
    leaderIntervention: { pending: { id: "iv-1", status: "pending" } } };
  const tasks = [notStarted, processing, completionPending, completed, abandon, terminated, intervention];
  const projection = buildTaskTimelineProjection(tasks, "2026-09", TODAY);
  const unscheduled = projection.lanes[0];

  assert.deepEqual(
    unscheduled.stages.map(({ value }) => value),
    [
      "unassigned",
      "pending_acceptance",
      "not_started",
      "processing",
      "completion_confirmation",
      "termination_confirmation",
      "leader_intervention",
      "completed",
      "terminated",
      "archived",
    ],
  );
  assert.deepEqual(unscheduled.stages.map(({ tasks: stageTasks }) => stageTasks), [
    [],
    [],
    [notStarted],
    [processing],
    [completionPending],
    [abandon],
    [intervention],
    [completed],
    [terminated],
    [],
  ]);
  assert.strictEqual(unscheduled.stages.find(stage => stage.value === "processing").tasks[0], processing);
});

test("lane tasks stay deduplicated and stably sorted before stage grouping", () => {
  const later = { id: "later", workflowState: "processing", estimatedCompletionDate: "2026-09-10" };
  const firstTie = { id: "first-tie", workflowState: "processing", estimatedCompletionDate: "2026-09-08" };
  const duplicate = { id: "later", workflowState: "completed", estimatedCompletionDate: "2026-09-09" };
  const secondTie = { id: "second-tie", workflowState: "processing", estimatedCompletionDate: "2026-09-08" };
  const projection = buildTaskTimelineProjection(
    [later, firstTie, duplicate, secondTie],
    "2026-09",
    TODAY,
  );
  const week = projection.lanes.find(({ key }) => key === "2026-09-07");

  assert.deepEqual(week.tasks, [firstTie, secondTie, later]);
  assert.deepEqual(
    week.stages.find(({ value }) => value === "not_started").tasks,
    [firstTie, secondTie, later],
  );
  assert.equal(week.tasks.includes(duplicate), false);
});
