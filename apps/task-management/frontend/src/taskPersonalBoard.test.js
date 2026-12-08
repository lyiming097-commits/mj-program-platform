import assert from "node:assert/strict";
import test from "node:test";
import { personalBoardTasks, personalBoardStages } from "./taskPersonalBoard.js";
import { groupPersonalTaskBranches, groupIncomingTaskBranches } from "./taskPersonalTaskGroups.js";
import { taskDeadlineBadge } from "./taskDeadlineBadge.js";

const task = (id, stage = "processing", children = []) => ({ id: `position:${id}`, taskId: id,
  kind: "task", workflowStage: stage,
  timelineEndDate: ["completed", "terminated"].includes(stage) ? "2026-10-25" : "", children });
const label = (id, children = []) => ({ id, kind: "category", children });
const ids = (items) => items.map((item) => item.taskId);
const today = "2026-10-26";

test("flattening retains carried descendants and shared paths while counting repeated tasks only once", () => {
  const a = task("a", "processing", [label("label", [task("b", "completed")])]);
  const root = { children: [{ children: [label("path", [a])] },
    { children: [{ ...a, id: "reference:a" }, task("c"), label("pure") ] }] };
  const before = structuredClone(root);
  assert.deepEqual(ids(personalBoardTasks(root)), ["a", "b", "c"]);
  assert.deepEqual(root, before);
  assert.deepEqual(personalBoardStages(personalBoardTasks(root), today).map((stage) =>
    [stage.value, ids(stage.tasks)]), [["unassigned", []], ["pending_acceptance", []], ["not_started", ["a", "c"]], ["processing", []],
    ["completion_confirmation", []], ["termination_confirmation", []], ["leader_intervention", []], ["completed", ["b"]], ["terminated", []], ["archived", []]]);
});

test("whole branches choose archive scope before stage columns, including incoming directories", () => {
  const root = { id: "root", children: [task("open", "processing", [task("done-child", "completed")]),
    task("done", "completed", [label("deep", [task("open-child")])]),
    label("ended", [task("closed", "completed"), task("stopped", "terminated")]), label("pure")] };
  const grouped = groupPersonalTaskBranches(root, today);
  assert.deepEqual(ids(personalBoardTasks(grouped, "active")), ["open", "done-child", "done", "open-child"]);
  assert.deepEqual(ids(personalBoardTasks(grouped, "archived")), ["closed", "stopped"]);
  const incoming = groupIncomingTaskBranches({ id: "incoming", children: [root] }, today);
  assert.deepEqual(ids(personalBoardTasks(incoming, "active")), ids(personalBoardTasks(grouped, "active")));
  assert.deepEqual(ids(personalBoardTasks(incoming, "archived")), ["closed", "stopped"]);
});

test("labels, pending previews and inaccessible task content do not become cards", () => {
  const root = { children: [{ ...task("label"), displayType: "label" },
    { ...task("pending"), quickCreate: true }, { ...task("hidden"), detailsRedacted: true },
    { ...task("context"), isProjectionContext: true }, { ...task("denied"), canViewDetails: false },
    { ...task("future"), startDate: "2026-10-30" }] };
  assert.deepEqual(ids(personalBoardTasks(root)), ["future"]);
  assert.deepEqual(ids(personalBoardStages(personalBoardTasks(root), today).find(stage => stage.value === "not_started").tasks), ["future"]);
});

test("today's ended tasks stay in the active collection with their live terminal stage until tomorrow", () => {
  const root = { id: "root", children: [task("done", "completed"), task("stopped", "terminated")]
    .map((node) => ({ ...node, timelineEndDate: today })) };
  for (const group of [groupPersonalTaskBranches, (root, date) => groupIncomingTaskBranches({ id: "incoming", children: [root] }, date)]) {
    const current = group(root, today);
    const active = personalBoardTasks(current, "active");
    assert.deepEqual(ids(active), ["done", "stopped"]);
    assert.deepEqual(personalBoardStages(active, today).map((stage) => ids(stage.tasks)), [[], [], [], [], [], [], [], ["done"], ["stopped"], []]);
    assert.deepEqual(personalBoardTasks(current, "archived"), []);
    assert.deepEqual(ids(personalBoardTasks(group(root, "2026-10-27"), "archived")), ["done", "stopped"]);
  }
});

test("intervention has its own personal board column and resolves back into the original stage", () => {
  const node = { ...task("intervention", "pending_confirmation"),
    leaderIntervention: { pending: { id: "iv-1", status: "pending" } } };
  const stages = personalBoardStages([node], today);
  assert.deepEqual(ids(stages.find(stage => stage.value === "leader_intervention").tasks), ["intervention"]);
  assert.deepEqual(ids(stages.find(stage => stage.value === "completion_confirmation").tasks), []);
  const resolved = personalBoardStages([{ ...node, leaderIntervention: { pending: null } }], today);
  assert.deepEqual(ids(resolved.find(stage => stage.value === "completion_confirmation").tasks), ["intervention"]);
});

test("shared countdown retains boundaries, clamping, missing dates and terminal task behavior", () => {
  const now = new Date("2026-10-26T04:00:00Z");
  const badge = (date, stage = "processing") => taskDeadlineBadge(date, stage, now);
  assert.equal(badge(null), null);
  assert.equal(badge("2026-02-30"), null);
  assert.equal(badge("2026-10-27", "completed"), null);
  assert.equal(badge("2026-10-27", "terminated"), null);
  assert.equal(badge("2026-10-30").tone, "upcoming");
  assert.equal(badge("2026-10-29").tone, "warning");
  assert.equal(badge("2026-10-26").label, "0");
  assert.equal(badge("2026-10-25").label, "+1");
  assert.equal(badge("2036-10-26").label, "-999");
  assert.equal(badge("2016-10-26").label, "+999");
});

test("countdown uses business midnight and accepts the reactive business date", () => {
  const midnight = new Date("2026-10-26T16:00:00Z");
  assert.equal(taskDeadlineBadge("2026-10-26", "processing", midnight).label, "+1");
  assert.equal(taskDeadlineBadge("2026-10-27", "processing", "2026-10-27").label, "0");
  assert.equal(taskDeadlineBadge("2026-10-27", "processing", "2026-10-28").label, "+1");
});
