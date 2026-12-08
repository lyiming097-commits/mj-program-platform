import assert from "node:assert/strict";
import test from "node:test";
import { departmentCollaborationBranches, departmentDispatchGroups, personalProgressGroups, workHub } from "./taskWorkHub.js";

const progressTask = (id, extra = {}) => ({ id, isTask: true, content: id, version: 1,
  createdByUserId: "other", assigneeUserId: "me", workflowStage: "processing", acceptanceState: "accepted",
  startDate: "2026-11-01", estimatedCompletionDate: "2026-12-14", ...extra });
const progressEvent = (task, extra = {}) => ({ id: task.id, task, kind: "progress", needsResponse: true,
  canRespond: true, requiresProgress: true, milestoneDate: "2026-11-24", reason: "20天登记进展", ...extra });

test("personal registration includes my required and optional reports, independent of sender and daily admission", () => {
  const mine = progressTask("mine", { createdByUserId: "me" });
  const received = progressTask("received");
  const excluded = [progressEvent(progressTask("pending", { acceptanceState: "pending_acceptance" })),
    progressEvent(progressTask("unassigned", { assigneeUserId: "" })),
    progressEvent(progressTask("outgoing", { createdByUserId: "me", assigneeUserId: "other" })),
    progressEvent(progressTask("department", { assigneeDepartmentId: "7" })),
    progressEvent(progressTask("completed", { workflowStage: "completed" })),
    progressEvent(progressTask("terminated", { workflowStage: "terminated" })),
    progressEvent(progressTask("assignment"), { kind: "assignment" }),
    progressEvent(progressTask("revoked"), { canRespond: false }),
    progressEvent(progressTask("answered"), { dismissedAt: "2026-11-24T01:00:00Z" }),
    progressEvent(progressTask("not-needed"), { needsResponse: false }),
    progressEvent(progressTask("redacted", { detailsRedacted: true }))];
  const rows = personalProgressGroups({ tasks: [mine, received], reminders: [...excluded,
    progressEvent(mine), progressEvent(received),
    progressEvent(progressTask("deadline"), { kind: "deadline", requiresProgress: false, remainingDays: 7 })], userId: "me", today: "2026-11-24" });
  assert.deepEqual(rows.map(row => row.title), ["待登记进度"]);
  assert.deepEqual(rows[0].children.map(row => row.taskId), ["deadline", "mine", "received"]);
  assert.equal(rows[0].children.every(row => row.dailyWorkActions.length === 1
    && row.dailyWorkActions[0].action === "progress" && row.dailyWorkActions[0].label === "确认进度"), true);
  assert.equal(rows[0].children[0].progressRequired, false);
});

test("pending intervention preserves already triggered reporting checkpoints", () => {
  const task = progressTask("intervention", { leaderIntervention: { pending: { id: "iv-1", status: "pending" } } });
  const rows = personalProgressGroups({ tasks: [task], reminders: [progressEvent(task)], userId: "me", today: "2026-11-24" })[0].children;
  assert.deepEqual(rows.map(row => row.taskId), ["intervention"]);
  assert.equal(rows[0].progressRequired, true);
  assert.equal(rows[0].dailyWorkActions[0].action, "progress");
});

test("personal report requirements follow the frozen checkpoint, including legacy deadline events", () => {
  const tasks = [progressTask("thirty", { estimatedCompletionDate: "2026-12-28" }),
    progressTask("ten"), progressTask("seven"), progressTask("overdue")];
  const events = tasks.map((task, index) => progressEvent(task, { kind: "deadline", requiresProgress: false,
    remainingDays: [30, 10, 7, -2][index] }));
  const rows = personalProgressGroups({ tasks, reminders: events, userId: "me", today: "2026-11-24" })[0].children;
  assert.equal(rows.length, 4);
  assert.deepEqual(Object.fromEntries(rows.map(row => [row.taskId, row.progressRequired])),
    { thirty: true, ten: true, seven: false, overdue: false });
});

test("registration coalesces task cards but retains each outstanding checkpoint until its own response", () => {
  const task = progressTask("1");
  const old = progressEvent(task, { id: "10", milestoneDate: "2026-11-14" });
  const next = progressEvent(task, { id: "20" });
  const args = { userId: "me", today: "2026-11-24" };
  let rows = personalProgressGroups({ ...args, reminders: [next, old, old] })[0].children;
  assert.equal(rows.length, 1); assert.equal(rows[0].pendingProgressCount, 2);
  assert.equal(rows[0].dailyWorkActions[0].id, "10");
  rows = personalProgressGroups({ ...args, reminders: [next, { ...old, dismissedAt: "2026-11-24T00:00:00Z" }] })[0].children;
  assert.equal(rows.length, 1); assert.equal(rows[0].pendingProgressCount, 1);
  assert.equal(rows[0].dailyWorkActions[0].id, "20");
  assert.equal(personalProgressGroups({ ...args, reminders: [] })[0].children.length, 0);
});

test("latest assignment or termination wins over older checkpoint data, delegated reporting stays read-only", () => {
  const task = progressTask("1");
  const args = { userId: "me", today: "2026-11-24" };
  for (const changed of [{ assigneeUserId: "other" }, { acceptanceState: "pending_acceptance" }, { workflowStage: "completed" }]) {
    const latest = { ...task, ...changed, version: 2 };
    assert.equal(personalProgressGroups({ ...args, tasks: [latest], reminders: [progressEvent(task)] })[0].children.length, 0);
    assert.equal(personalProgressGroups({ ...args, reminders: [progressEvent(task), progressEvent(latest, { id: "2" })] })[0].children.length, 0);
  }
  const rows = personalProgressGroups({ ...args, readOnly: true,
    reminders: [progressEvent(task, { canRespond: false, requiresProgress: false })] })[0].children;
  assert.equal(rows.length, 1); assert.deepEqual(rows[0].dailyWorkActions, []);
  assert.equal(rows[0].personalWorkReadOnly, true);
});

test("daily collaboration contains only incoming and outgoing reminders, with no embedded pool", () => {
  const collaboration = [{ id: "daily:incoming", children: [{ id: "task-1" }] },
    { id: "daily:outgoing", children: [] }];
  for (const direction of [undefined, "pool", "incoming", "outgoing"]) {
    const root = workHub({ id: "daily:hub", direction, collaboration, poolCount: 9 });
    assert.deepEqual(root.dailyWorkDirections.map(item => [item.value, item.count]), [["incoming", 1], ["outgoing", 0]]);
    assert.equal(root.dailyWorkDirection, direction === "outgoing" ? "outgoing" : "incoming");
    assert.equal(root.summaryCount, 1);
    assert.equal(root.children[0].id, "daily:hub:board");
    assert.equal(root.children[0].dailyWorkBoard, true);
    assert.equal(root.children[0].taskPoolBoard, undefined);
  }
});

test("department progress merges receiving directions and preserves task identity, dates and outgoing reminders", () => {
  const row = (id, relationship, fields = {}) => ({ relationship,
    task: { id, content: id, workflowStage: "processing", startDate: "2026-11-17", estimatedCompletionDate: "2026-11-27" }, ...fields });
  const groups = departmentCollaborationBranches({ departmentId: "7", items: [
    row("old", "incoming", { progressRecorded: true, progressRecordedAt: "2026-11-17T09:00:00+08:00" }),
    row("pending", "dept_incoming", { progressRequired: true }),
    row("recent", "dept_incoming", { progressRecorded: true, progressRecordedAt: "2026-11-17T12:00:00+08:00" }),
    row("optional", "incoming", { needsResponse: true, canRespond: true, progressRequired: false, checkpointRemainingDays: 7 }),
    row("only-reminder", "incoming"), row("sent", "outgoing"), row("sent-dept", "dept_outgoing"),
  ] }, "2026-11-17");
  const display = departmentDispatchGroups(groups);
  assert.deepEqual(display.map(group => group.title), ["待登记进度", "部门交办个人的", "本部门交办给其他部门的"]);
  assert.deepEqual(display[0].children.map(task => task.taskId), ["optional", "pending", "recent", "old"]);
  assert.equal(display[0].children[1].id, "department-work:7:dept_incoming:task:pending");
  assert.equal(display[0].children[1].dailyWorkRelationship, "dept_incoming");
  assert.equal(display[0].children[0].canRespond, true);
  assert.equal(display[0].children[0].progressRequired, false);
  assert.equal(display[1], groups[2]);
  assert.equal(display[2], groups[3]);
  assert.equal(groups[0].children.some(task => task.taskId === "only-reminder"), true);
});

test("department reporting preserves actual recipient and frozen checkpoint under a consolidated display group", () => {
  const task = { id: "1", content: "三十天提醒后延期", assigneeDepartmentId: "8", workflowStage: "processing",
    estimatedCompletionDate: "2026-12-28", availableProcessActions: ["progress"] };
  const groups = departmentCollaborationBranches({ departmentId: "7", date: "2026-11-24", items: [{ task,
    relationship: "incoming", remainingDays: 34, checkpointRemainingDays: 30,
    progressRequired: true, canRespond: true, needsResponse: true }] }, "2026-11-24");
  const row = departmentDispatchGroups(groups)[0].children[0];
  assert.equal(row.remainingDays, 34);
  assert.equal(row.checkpointRemainingDays, 30);
  assert.equal(row.progressRequired, true);
  assert.equal(row.departmentReminderGroupId, "7");
  assert.deepEqual(row.reminderContext, { kind: "department", departmentId: "8", date: "2026-11-24" });
});

test("all progress records survive a new checkpoint, including multiple registrations for one task", () => {
  const task = { id: "1", content: "每次登记", workflowStage: "processing", estimatedCompletionDate: "2026-11-27" };
  const groups = departmentCollaborationBranches({ departmentId: "7",
    items: [{ task, relationship: "incoming", progressRequired: true, progressRecorded: false }],
    progressHistory: [
      { task, relationship: "incoming", progressRecordId: "2", progressRecordedAt: "2026-11-07T10:00:00+08:00" },
      { task, relationship: "incoming", progressRecordId: "3", progressRecordedAt: "2026-11-08T10:00:00+08:00" },
    ],
  }, "2026-11-17");
  const tasks = departmentDispatchGroups(groups)[0].children;
  assert.deepEqual(tasks.map(task => task.progressRecordId), ["", "3", "2"]);
  assert.deepEqual(tasks.map(task => task.taskId), ["1", "1", "1"]);
  assert.equal(new Set(tasks.map(task => task.id)).size, 3);
  assert.equal(tasks[0].progressRequired, true);
  assert.equal(tasks[1].progressRecorded, true);
});
