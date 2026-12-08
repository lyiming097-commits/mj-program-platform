import test from "node:test";
import assert from "node:assert/strict";
import { dailyCollaborationBranches, dailyWorkDayBranches } from "./taskDailyWork.js";
import { filterTaskTreeByWorkflowStages } from "./taskTreeWorkflowFilter.js";
import { todoTimelineDayPickerTree } from "./taskTodoTimelineDayPicker.js";
import { createTreeLayout } from "./treeLayout.js";

const today = "2026-11-16";
const task = (id, extra = {}) => ({ id, isTask: true, version: 1, content: `任务 ${id}`,
  createdByUserId: "me", assigneeUserId: "other", workflowStage: "processing", ...extra });
const branches = (tasks, extra = {}) => dailyCollaborationBranches({ tasks, today, userId: "me", ...extra });

test("incoming and outgoing reminders retain tasks awaiting acceptance", () => {
  const result = branches([
    task("outgoing", { acceptanceState: "pending_acceptance", estimatedCompletionDate: today }),
    task("incoming", { acceptanceState: "pending_acceptance", createdByUserId: "other", assigneeUserId: "me", estimatedCompletionDate: today }),
  ]);
  assert.deepEqual(result.map(group => group.children.map(node => node.taskId)), [["outgoing"], ["incoming"]]);
});

test("intervention keeps due incoming and outgoing tasks in the daily reminder collection", () => {
  const leaderIntervention = { pending: { id: "iv-1", status: "pending" } };
  const result = branches([
    task("outgoing", { leaderIntervention, estimatedCompletionDate: today }),
    task("incoming", { leaderIntervention, createdByUserId: "other", assigneeUserId: "me", estimatedCompletionDate: today }),
  ]);
  assert.deepEqual(result.map(group => group.children.map(node => [node.taskId, node.workflowState])),
    [[["outgoing", "leader_intervention"]], [["incoming", "leader_intervention"]]]);
});

test("daily collaboration uses actual directions and actionable reasons, with task identity deduplication", () => {
  const due = task("1", { estimatedCompletionDate: today });
  const result = branches([due, due,
    task("2", { createdByUserId: "other", assigneeUserId: "me", estimatedCompletionDate: "2026-11-15" }),
    task("3", { assigneeUserId: "me", estimatedCompletionDate: today }),
    task("4", { assigneeUserId: "", estimatedCompletionDate: today }),
    task("5"), task("6", { estimatedCompletionDate: today, canViewDetails: false }),
    task("7", { estimatedCompletionDate: today, isTask: false }),
    task("8", { estimatedCompletionDate: today, workflowStage: "completed" }),
    task("9", { createdByUserId: "other", assigneeUserId: "third", estimatedCompletionDate: today }),
  ]);
  assert.deepEqual(result.map(group => group.children.map(node => node.taskId)), [["1"], ["2"]]);
  assert.deepEqual(result[0].children[0].dailyWorkReasons, ["今天到期"]);
  assert.equal(result[0].children[0].canMove, false);
});

test("pending review enters both directions without deadlines or review rights while ended tasks need admission", () => {
  const result = branches([
    task("1", { workflowStage: "completed", processReadState: { unreadCount: 2 } }),
    task("2", { workflowStage: "pending_confirmation", availableProcessActions: ["archived"] }),
    task("3", { workflowStage: "pending_confirmation", availableProcessActions: [] }),
    task("4", { createdByUserId: "other", assigneeUserId: "me", workflowStage: "pending_confirmation",
      estimatedCompletionDate: "2026-11-29", availableProcessActions: [] }),
    task("5", { createdByUserId: "other", assigneeUserId: "me", workflowStage: "pending_confirmation",
      canViewDetails: false }),
  ]);
  assert.deepEqual(result.map(group => group.children.map(node => node.taskId)), [["2", "3"], ["4"]]);
  assert.deepEqual(result[0].children[0].dailyWorkReasons, ["待我确认"]);
  assert.deepEqual(result[1].children[0].dailyWorkReasons, []);
  assert.deepEqual(result[1].children[0].availableProcessActions, [], "seeing pending review does not grant review rights");
  const filtered = filterTaskTreeByWorkflowStages(result[0], ["processing"], today);
  assert.equal(filtered.children.length, 2);
  assert.equal(branches([task("1", { workflowStage: "completed", processReadState: { unreadCount: 2 } })],
    { getReadState: () => ({ unreadCount: 0 }) })[0].children.length, 0, "marking read uses the current personal cursor");
});

test("today admissions retain both terminal states, recheck access/direction and expire on date change", () => {
  const active = task("1", { estimatedCompletionDate: today });
  const dailyBoard = { date: today, items: [{ task: active, relationship: "outgoing", admitted: true }] };
  for (const workflowStage of ["completed", "terminated"]) {
    const ended = { ...active, version: 2, workflowStage };
    const reminders = [{ id: "10", task: active, canRespond: true, reason: "节点提醒" }];
    const rows = branches([ended], { dailyBoard, reminders })[0].children;
    assert.equal(rows.length, 1);
    assert.equal(rows[0].workflowState, workflowStage);
    assert.deepEqual(rows[0].dailyWorkActions, [], "stale reminders cannot offer actions for an ended task");
    assert.deepEqual(rows[0].dailyWorkReasons, []);
    assert.equal(branches([ended], { dailyBoard, today: "2026-11-17" })[0].children.length, 0);
    assert.equal(branches([{ ...ended, canViewDetails: false }], { dailyBoard })[0].children.length, 0);
    assert.equal(branches([{ ...ended, createdByUserId: "other", assigneeUserId: "me" }], { dailyBoard })[1].children.length, 0);
  }
  assert.equal(branches([active], { dailyBoard: null })[0].children.length, 0, "initial cards wait for server admission");
  assert.equal(branches([active], { dailyBoard: { date: today, items: [] } })[0].children.length, 0);
  assert.equal(branches([], { dailyBoard })[0].children.length, 1, "admitted tasks need no saved plan position");
});

test("overdue tasks stay eligible without an overdue label and sort by days overdue then nearest due", () => {
  const rows = branches([
    task("8", { processReadState: { unreadCount: 1 } }),
    task("4", { estimatedCompletionDate: "2026-11-17", processReadState: { unreadCount: 1 } }),
    task("3", { estimatedCompletionDate: today }),
    task("2", { estimatedCompletionDate: "2026-11-15" }),
    task("1", { estimatedCompletionDate: "2026-10-10" }),
    task("5", { estimatedCompletionDate: "2026-12-01", processReadState: { unreadCount: 1 } }),
  ])[0].children;
  assert.deepEqual(rows.map(row => row.taskId), ["1", "2", "3", "4", "5", "8"]);
  assert.deepEqual(rows[0].dailyWorkReasons, []);
  assert.deepEqual(rows[1].dailyWorkReasons, []);
  assert.ok(rows.every(row => !row.dailyWorkReasons.includes("已逾期")));
});

test("live reminders merge by task and preserve individual response identities, delegated view is read-only", () => {
  const pending = task("1");
  const reminders = [ { id: "10", task: pending, reason: "20 天进度节点", canRespond: true },
    { id: "11", task: pending, reason: "新交办任务", canDismiss: true } ];
  const node = branches([pending], { reminders })[0].children[0];
  assert.equal(node.dailyWorkActions.length, 2);
  assert.deepEqual(node.dailyWorkActions.map(action => action.id), ["10", "11"]);
  assert.equal(node.dailyWorkActions[0].label, "确认进度");
  assert.equal(branches([pending], { reminders, readOnly: true })[0].children[0].dailyWorkActions.length, 0);
  assert.equal(branches([task("1", { canViewDetails: false })], { reminders })[0].children.length, 0);
});

test("unanswered progress and confirmation checkpoints precede overdue tasks, nearest deadline first", () => {
  const tasks = [
    task("1", { estimatedCompletionDate: "2026-11-01" }),
    task("2", { estimatedCompletionDate: "2026-11-15" }),
    task("3", { estimatedCompletionDate: "2026-12-06", processReadState: { unreadCount: 1 } }),
    task("4", { estimatedCompletionDate: "2026-11-26", processReadState: { unreadCount: 1 } }),
    task("5", { processReadState: { unreadCount: 1 } }),
    task("6", { estimatedCompletionDate: "2026-11-17", processReadState: { unreadCount: 1 } }),
  ];
  const reminders = [
    { id: "10", task: tasks[2], kind: "progress", canRespond: true, reason: "20天节点" },
    { id: "11", task: tasks[3], kind: "deadline", needsResponse: true, canRespond: true, reason: "10天节点" },
    { id: "12", task: tasks[0], kind: "assignment", canDismiss: true, reason: "新交办" },
    { id: "13", task: tasks[4], kind: "deadline", needsResponse: true, canRespond: true, reason: "改期保留" },
  ];
  const ids = extra => branches(tasks, extra)[0].children.map(row => row.taskId);
  assert.deepEqual(ids({ reminders }), ["4", "3", "5", "1", "2", "6"]);
  const readOnly = reminders.map(event => ({ ...event, needsResponse: event.canRespond === true, canRespond: false }));
  assert.deepEqual(ids({ reminders: readOnly, readOnly: true }), ["4", "3", "5", "1", "2", "6"]);
  assert.ok(branches(tasks, { reminders: readOnly, readOnly: true })[0].children.every(row => !row.dailyWorkActions.length));
  const answered = reminders.map(event => ({ ...event, dismissedAt: today }));
  assert.deepEqual(ids({ reminders: answered }), ["1", "2", "6", "4", "3", "5"], "responded cards revert to ordinary ordering if still eligible");
  assert.deepEqual(ids({ reminders: reminders.map(event => ({ ...event, needsResponse: false, canRespond: false })) }),
    ["1", "2", "6", "4", "3", "5"], "non-actionable reminders do not pin cards");
  const ended = { ...tasks[2], version: 2, workflowStage: "completed" };
  const dailyBoard = { date: today, items: [{ task: ended, relationship: "outgoing", admitted: true }] };
  assert.equal(branches([ended], { reminders, dailyBoard })[0].children[0].dailyWorkNeedsResponse, false);
});

test("a retained checkpoint keeps the card after rescheduling while showing current task dates", () => {
  const original = task("1", { estimatedCompletionDate: "2026-11-26" });
  const current = { ...original, version: 2, estimatedCompletionDate: "2026-11-29" };
  const reason = "今日已提醒（触发时剩 10 天），预计完成日期已调整";
  const reminders = [{ id: "10", task: original, kind: "deadline", canRespond: true,
    milestoneDate: today, remainingDays: 10, deadlineChanged: true, reason }];
  const nodes = branches([current], { reminders })[0].children;
  assert.equal(nodes.length, 1);
  assert.equal(nodes[0].estimatedCompletionDate, "2026-11-29");
  assert.deepEqual(nodes[0].dailyWorkReasons, [reason]);
  assert.equal(nodes[0].dailyWorkActions[0].id, "10");
  assert.equal(branches([current])[0].children.length, 0, "no stale client pin remains once the server retires the event");
});

test("plans preserve day identity and descendants without embedding dispatch reminders", () => {
  const planned = { id: "position:1", kind: "task", children: [{ id: "completed-child", children: [] }] };
  const day = { id: "todo-timeline:day:2026-11:2026-11-16", sourceId: "day-source", timelineDate: today,
    timelineType: "day", timelineDailyArrangements: true, title: "星期一", canCreateTask: true, children: [planned] };
  const collaboration = branches([task("2", { estimatedCompletionDate: today })]);
  const result = dailyWorkDayBranches(day, { today, userId: "me", collaboration });
  assert.deepEqual(result.map(node => node.title), ["我的工作计划"]);
  assert.equal(result[0].id, day.id);
  assert.equal(result[0].sourceId, day.sourceId);
  assert.equal(result[0].subtitle, "星期一 11月16日");
  assert.equal(result[0].canCreateTask, true);
  assert.equal(result[0].children[0], planned);
  const layout = createTreeLayout({ id: "calendar", children: result });
  assert.equal(layout.nodes.some(node => node.source.dailyWorkTask || node.source.dailyWorkBoard), false);
  assert.ok(layout.nodes.some(node => node.id === planned.id));
  for (const date of ["2026-11-15", "2026-11-17"]) {
    const other = dailyWorkDayBranches({ ...day, timelineDate: date }, { today, userId: "me", collaboration });
    assert.equal(other.length, 1, "other days have no empty collaboration group");
    assert.equal(other[0].children[0], planned);
  }
});

test("calendar and week contain only dated plans, with no live dispatch summary", () => {
  const dates = Array.from({ length: 7 }, (_, index) => `2026-11-${16 + index}`);
  const dayId = date => `todo-timeline:day:2026-11:${date}`;
  const days = dates.flatMap((date, index) => dailyWorkDayBranches({ id: dayId(date),
    title: `星期${index + 1}`, timelineDate: date, timelineType: "day", canCreateTask: true,
    children: [{ id: `task-${date}`, kind: "task" }] },
  { today, userId: "me", collaboration: branches([task("2", { estimatedCompletionDate: today })]) }));
  const root = { id: "todo-timeline:root", children: [{ id: "todo-timeline:month-picker",
    timelineMonthOptions: [], children: [{ id: "todo-timeline:week:2026-11:week", children: days }] }] };
  const before = structuredClone(root);
  const options = { monthKey: "2026-11", weekKey: "week", date: today, calendar: { today } };
  const current = todoTimelineDayPickerTree(root, options);
  assert.deepEqual(current.children.map(node => node.title), ["我的工作计划"]);
  assert.equal(current.timelineSelectionId, dayId(today));
  assert.equal(current.timelineDayOptions.length, 7, "collaboration is not a calendar date");
  const tomorrow = todoTimelineDayPickerTree(root, { ...options, date: dates[1] });
  assert.deepEqual(tomorrow.children.map(node => node.id), [dayId(dates[1])]);
  const week = todoTimelineDayPickerTree(root, { ...options, weekSelected: true });
  assert.deepEqual(week.children.map(node => node.id), dates.map(dayId));
  assert.ok(week.children.every(node => node.collapsible && node.canCreateTask && node.subtitle));
  assert.deepEqual(root, before, "calendar projection does not rewrite paths or saved content");
});
