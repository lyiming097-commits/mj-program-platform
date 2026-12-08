import assert from "node:assert/strict";
import test from "node:test";

import { filterTaskTreeByWorkflowStages, isTaskWorkflowColorEnabled } from "./taskTreeWorkflowFilter.js";
import { TASK_WORKFLOW_STATES } from "./taskWorkflow.js";
import { buildPersonalTaskSummaries } from "./taskPersonalSummaries.js";

function task(id, workflowState, children = [], extra = {}) {
  return { id, nodeId: id, kind: "task", workflowState, startDate: "2000-01-01", children, ...extra };
}

function category(id, children = []) {
  return { id, kind: "category", children };
}

test("source navigation temporarily reveals only the located position and its path", () => {
  const tree = category("root", [task("parent", "completed", [task("target", "completed"), task("sibling", "completed")])]);
  const filtered = filterTaskTreeByWorkflowStages(tree, [], "2026-11-13", "target");
  assert.deepEqual(filtered.children[0].children.map(node => node.id), ["target"]);
  assert.equal(filtered.children[0].workflowFilterContext, true);
  assert.equal(filterTaskTreeByWorkflowStages(tree, [], "2026-11-13").children.length, 0);
  assert.equal(tree.children[0].children.length, 2);
});

test("all stages keep every persisted task's stage color", () => {
  const allStages = TASK_WORKFLOW_STATES.map((state) => state.value);
  for (const state of ["processing", "pending_confirmation", "completed", "terminated"]) {
    assert.equal(isTaskWorkflowColorEnabled(task(state, state), allStages), true);
  }
  assert.equal(isTaskWorkflowColorEnabled(task("future", "processing", [], {
    startDate: "2999-01-01",
  }), allStages), true);
});

test("intervention filters independently while preserving paths and the stored stage", () => {
  const intervention = task("intervention", "processing", [], { workflowStage: "processing",
    leaderIntervention: { pending: { id: "iv-1", status: "pending" } } });
  const root = category("root", [task("parent", "completed", [intervention]), task("other", "processing")]);
  const filtered = filterTaskTreeByWorkflowStages(root, ["leader_intervention"]);
  assert.deepEqual(filtered.children.map(node => node.id), ["parent"]);
  assert.deepEqual(filtered.children[0].children.map(node => node.id), ["intervention"]);
  assert.equal(filtered.children[0].workflowFilterContext, true);
  assert.equal(isTaskWorkflowColorEnabled(intervention, ["processing"]), false);
  assert.equal(isTaskWorkflowColorEnabled(intervention, ["leader_intervention"]), true);
  assert.equal(intervention.workflowStage, "processing");
  assert.equal(isTaskWorkflowColorEnabled({ ...intervention, leaderIntervention: { pending: null } }, ["processing"]), true);
});

test("no stages make all persisted tasks white but leave categories and roots unchanged", () => {
  const tree = Object.freeze({
    id: "scope-root:company",
    kind: "map",
    fixedRoot: true,
    children: [category("sales", [task("proposal", "processing")])],
  });
  const categoryNode = tree.children[0];
  const taskNode = categoryNode.children[0];

  assert.equal(isTaskWorkflowColorEnabled(tree, []), true);
  assert.equal(isTaskWorkflowColorEnabled(categoryNode, []), true);
  assert.equal(isTaskWorkflowColorEnabled(taskNode, []), false);
  assert.strictEqual(tree.children[0], categoryNode);
  assert.strictEqual(categoryNode.children[0], taskNode);
});

test("unselected parent tasks remain white even when a descendant matches", () => {
  const tree = category("root", [
    task("parent", "processing", [
      task("selected-child", "completed"),
      task("other-child", "terminated"),
    ]),
  ]);

  assert.equal(isTaskWorkflowColorEnabled(tree, ["completed"]), true);
  assert.equal(isTaskWorkflowColorEnabled(tree.children[0], ["completed"]), false);
  assert.equal(isTaskWorkflowColorEnabled(tree.children[0].children[0], ["completed"]), true);
  assert.equal(isTaskWorkflowColorEnabled(tree.children[0].children[1], ["completed"]), false);
  assert.deepEqual(tree.children[0].children.map((node) => node.id), ["selected-child", "other-child"]);
});

test("empty categories, projection groups, and fixed roots remain independent of stage colors", () => {
  const root = { kind: "map", fixedRoot: true, children: [
    { kind: "map", projectionGroup: true, children: [category("empty")] },
    category("with-task", [task("not-selected", "terminated")]),
  ] };

  assert.equal(isTaskWorkflowColorEnabled(root, ["processing"]), true);
  assert.equal(isTaskWorkflowColorEnabled(root.children[0], ["processing"]), true);
  assert.equal(isTaskWorkflowColorEnabled(root.children[0].children[0], ["processing"]), true);
  assert.equal(isTaskWorkflowColorEnabled(root.children[1], ["processing"]), true);
  assert.equal(isTaskWorkflowColorEnabled(root.children[1].children[0], ["processing"]), false);
});

test("future start dates use the not-started color instead of processing", () => {
  const future = task("future", "processing", [], { startDate: "2999-01-01" });
  const started = task("started", "processing", [], { startDate: "2000-01-01" });

  assert.equal(isTaskWorkflowColorEnabled(future, ["not_started"]), true);
  assert.equal(isTaskWorkflowColorEnabled(future, ["processing"]), false);
  assert.equal(isTaskWorkflowColorEnabled(started, ["not_started"]), false);
  assert.equal(isTaskWorkflowColorEnabled(started, ["processing"]), true);
});

test("the existing daily date refresh can update stage colors without changing the node", () => {
  const node = task("tomorrow", "processing", [], { startDate: "2026-09-21" });

  assert.equal(isTaskWorkflowColorEnabled(node, ["not_started"], "2026-09-20"), true);
  assert.equal(isTaskWorkflowColorEnabled(node, ["not_started"], "2026-09-21"), false);
  assert.equal(isTaskWorkflowColorEnabled(node, ["processing"], "2026-09-21"), true);
  assert.equal(node.startDate, "2026-09-21");
});

test("both legacy confirmation states retain the unified pending color", () => {
  const completing = task("completing", "completion_pending");
  const terminating = task("terminating", "processing", [], {
    hasPendingAbandonRequest: true,
  });

  assert.equal(isTaskWorkflowColorEnabled(completing, ["pending_confirmation"]), true);
  assert.equal(isTaskWorkflowColorEnabled(terminating, ["pending_confirmation"]), true);
  assert.equal(isTaskWorkflowColorEnabled(terminating, ["processing"]), false);
  assert.equal(isTaskWorkflowColorEnabled(completing, ["completion_confirmation"]), true);
  assert.equal(isTaskWorkflowColorEnabled(completing, ["termination_confirmation"]), false);
  assert.equal(isTaskWorkflowColorEnabled(terminating, ["termination_confirmation"]), true);
  assert.equal(isTaskWorkflowColorEnabled(terminating, ["completion_confirmation"]), false);
});

test("repeated locations are never hidden or recolored by a descendant's stage", () => {
  const sharedOccurrences = [
    task("first", "processing", [task("completed-child", "completed")], { taskId: "shared" }),
    task("second", "processing", [], { taskId: "shared" }),
  ];

  assert.equal(isTaskWorkflowColorEnabled(sharedOccurrences[0], ["completed"]), false);
  assert.equal(isTaskWorkflowColorEnabled(sharedOccurrences[1], ["completed"]), false);
  assert.equal(isTaskWorkflowColorEnabled(sharedOccurrences[0].children[0], ["completed"]), true);
  assert.deepEqual(sharedOccurrences.map((node) => node.id), ["first", "second"]);
});

test("unfinished quick-create tasks keep their editor color with all stages off", () => {
  assert.equal(isTaskWorkflowColorEnabled(task("draft", "processing", [], {
    quickCreate: true,
  }), []), true);
  assert.equal(isTaskWorkflowColorEnabled(null, []), true);
});

test("unselected task leaves and branches with only labels disappear", () => {
  const root = category("root", [task("done", "completed"), task("open", "processing"),
    task("label-only", "completed", [category("note")]), category("independent-note")]);
  const before = JSON.stringify(root);
  const result = filterTaskTreeByWorkflowStages(root, ["processing"]);
  assert.deepEqual(result.children.map(node => node.id), ["open", "independent-note"]);
  assert.equal(JSON.stringify(root), before);
});

test("only ancestor paths to selected recursive tasks remain white through unselected parents", () => {
  const root = category("root", [task("a", "completed", [category("label", [
    task("b", "terminated", [task("shown", "processing"), task("hidden", "completed")]),
    task("hidden-sibling", "completed")]), task("unrelated", "completed")])]);
  const result = filterTaskTreeByWorkflowStages(root, ["processing"]);
  const a = result.children[0], b = a.children[0].children[0];
  assert.equal(a.workflowFilterContext, true);
  assert.equal(b.workflowFilterContext, true);
  assert.deepEqual(a.children.map(node => node.id), ["label"]);
  assert.deepEqual(a.children[0].children.map(node => node.id), ["b"]);
  assert.deepEqual(b.children.map(node => node.id), ["shown"]);
  assert.equal(isTaskWorkflowColorEnabled(a, ["processing"]), false);
  assert.equal(isTaskWorkflowColorEnabled(b.children[0], ["processing"]), true);
});

test("selected parents do not bypass filtering for their children and restoring stages restores layout", () => {
  const root = category("root", [task("a", "processing", [task("done", "completed")])]);
  const result = filterTaskTreeByWorkflowStages(root, ["processing"]);
  assert.deepEqual(result.children[0].children, []);
  assert.strictEqual(filterTaskTreeByWorkflowStages(root, TASK_WORKFLOW_STATES.map(state => state.value)), root);
  assert.equal(root.children[0].children[0].id, "done");
});

test("repeated task locations are filtered by their own descendant paths, not task identity", () => {
  const root = category("root", [task("first", "completed", [task("shown", "processing")], { taskId: "shared" }),
    task("second", "completed", [], { taskId: "shared" })]);
  assert.deepEqual(filterTaskTreeByWorkflowStages(root, ["processing"]).children.map(node => node.id), ["first"]);
});

test("all stages off preserves roots, standalone labels and pending creation without retaining ordinary tasks", () => {
  const root = { id: "root", kind: "map", fixedRoot: true, children: [category("empty"),
    task("hidden", "processing"), task("parent", "completed", [task("draft", "processing", [], { quickCreate: true })])] };
  const result = filterTaskTreeByWorkflowStages(root, []);
  assert.deepEqual(result.children.map(node => node.id), ["empty", "parent"]);
  assert.equal(result.children[1].workflowFilterContext, true);
  assert.equal(result.children[1].children[0].id, "draft");
});

test("archive references and original tasks use the same current-date stage filter", () => {
  const archived = task("archived", "not_started", [], {
    archiveRecordId: "archive-1", manualArchive: true, startDate: "2026-11-13", workflowStage: "processing",
  });
  const live = task("live", "not_started", [], { startDate: "2026-11-13", workflowStage: "processing" });
  const root = category("root", [archived, live]);
  assert.equal(isTaskWorkflowColorEnabled(archived, ["not_started"], "2026-11-14"), false);
  assert.equal(isTaskWorkflowColorEnabled(archived, ["processing"], "2026-11-14"), true);
  assert.equal(isTaskWorkflowColorEnabled(live, ["processing"], "2026-11-14"), true);
  assert.deepEqual(filterTaskTreeByWorkflowStages(root, ["not_started"], "2026-11-14").children.map(node => node.id), []);
  assert.deepEqual(filterTaskTreeByWorkflowStages(root, ["processing"], "2026-11-14").children.map(node => node.id), ["archived", "live"]);
});

test("empty outgoing assignee groups disappear with excluded tasks and return when their stages are selected", () => {
  const today = "2026-11-13";
  const { outgoing } = buildPersonalTaskSummaries({ userId: "me", today, tasks: [
    { id: "1", content: "待处理", createdByUserId: "me", assigneeUserId: "open-person", workflowStage: "processing", startDate: today },
    { id: "2", content: "已办结", createdByUserId: "me", assigneeUserId: "done-person", workflowStage: "completed" },
    { id: "3", content: "同组已办结", createdByUserId: "me", assigneeUserId: "open-person", workflowStage: "completed" },
  ] });
  const before = JSON.stringify(outgoing);
  const shown = filterTaskTreeByWorkflowStages(outgoing, ["processing"], today);
  assert.deepEqual(shown.children.map(node => node.title), ["open-person"]);
  assert.equal(shown.children[0].children[0].taskId, "1");
  assert.equal(shown.children[0].summaryCount, 1);
  assert.equal(shown.children[0].meta, "1项");
  assert.equal(shown.summaryCount, 3, "the fixed entry keeps the total across stages");
  const empty = filterTaskTreeByWorkflowStages(outgoing, [], today);
  assert.equal(empty.id, outgoing.id);
  assert.deepEqual(empty.children, []);
  assert.strictEqual(filterTaskTreeByWorkflowStages(outgoing, ["processing", "completed"], today), outgoing);
  assert.equal(JSON.stringify(outgoing), before);
  const ordinary = { ...category("manual-archive-label"), manualArchive: true };
  assert.strictEqual(filterTaskTreeByWorkflowStages(ordinary, [], today), ordinary);
});
