import assert from "node:assert/strict";
import test from "node:test";
import { capturePersonalTaskCollapseState, restorePersonalTaskCollapsedIds } from "./taskPersonalTaskCollapseState.js";

function fixture(date = "2026-10-20", incoming = false) {
  const prefix = `todo-timeline:day:${date.slice(0, 7)}:${date}`;
  const task = (id, children = []) => ({ id: `task:todo-timeline:${date.slice(0, 7)}:${date}:node:${id}`, children });
  const branch = task("1", [task("child", [task("deep")])]);
  const active = { id: `${prefix}:tasks-active`, timelineTaskGroupRoot: true, timelineTaskGroup: "active",
    children: incoming ? [{ id: `todo-timeline:category:${date.slice(0, 7)}:${date}:source:company:tasks-active`,
      children: [branch] }] : [branch] };
  const archived = { id: `${prefix}:tasks-archived`, timelineTaskGroupRoot: true, timelineTaskGroup: "archived",
    children: [task("ended", [task("ended-child")])] };
  return { id: "outside", children: [active, archived, { id: "unrelated", children: [task("other")] }] };
}

test("both modes open only the active group and fold every nested branch by default", () => {
  for (const incoming of [false, true]) {
    const tree = fixture(undefined, incoming);
    const collapsed = restorePersonalTaskCollapsedIds(tree, new Set(["outside"]), null);
    assert.equal(collapsed.has(tree.children[0].id), false);
    assert.equal(collapsed.has(tree.children[1].id), true);
    assert.equal(collapsed.has(tree.children[0].children[0].id), true);
    assert.equal(collapsed.has(tree.children[1].children[0].id), true);
    assert.equal(collapsed.has("outside"), true);
    assert.equal(collapsed.has("unrelated"), false);
  }
});

test("folded ancestors retain each descendant's independent state across days and months", () => {
  for (const incoming of [false, true]) {
    const tree = fixture(undefined, incoming);
    const collapsed = restorePersonalTaskCollapsedIds(tree, [], null);
    collapsed.add(tree.children[0].id);
    collapsed.delete(tree.children[0].children[0].id);
    collapsed.delete(tree.children[1].id);
    const saved = capturePersonalTaskCollapseState(tree, collapsed);
    assert.equal(JSON.stringify(saved).includes("2026-10-20"), false);
    const next = fixture("2026-11-01", incoming);
    const restored = restorePersonalTaskCollapsedIds(next, [], saved);
    assert.equal(restored.has(next.children[0].id), true);
    assert.equal(restored.has(next.children[0].children[0].id), false);
    assert.equal(restored.has(next.children[1].id), false);
    assert.equal(restored.has(next.children[1].children[0].id), true);
  }
});

test("new branches use defaults; linked occurrences and unrelated date folding stay independent", () => {
  const tree = fixture();
  const branch = tree.children[0].children[0];
  const reference = { ...branch, id: `${branch.id}:reference:2` };
  tree.children[0].children.push(reference);
  const collapsed = restorePersonalTaskCollapsedIds(tree, [], null);
  collapsed.delete(branch.id);
  const saved = capturePersonalTaskCollapseState(tree, collapsed);
  tree.children[0].children.push({ id: "new", children: [{ id: "new-child" }] });
  const restored = restorePersonalTaskCollapsedIds(tree, ["unrelated"], saved);
  assert.equal(restored.has(branch.id), false);
  assert.equal(restored.has(reference.id), true);
  assert.equal(restored.has("new"), true);
  assert.equal(restored.has("unrelated"), true);
  assert.equal(saved.collapsedNodeIds.includes("unrelated"), false);
});

test("empty groups and temporary editors do not create folding records", () => {
  const tree = fixture();
  tree.children[0].children = [{ id: "editor", quickCreate: true }];
  const saved = capturePersonalTaskCollapseState(tree, new Set());
  assert.equal(saved.expandedNodeIds.includes("editor"), false);
  assert.equal(saved.expandedNodeIds.includes(tree.children[0].id), false);
});

test("ungrouped personal tree restores legacy horizon folding and retains hidden branches across dates", () => {
  const tree = fixture();
  const branch = tree.children[0].children[0];
  const shared = { id: "todo-timeline:day:2026-10:2026-10-20", timelinePersonalTaskRoot: true,
    children: [branch, tree.children[1].children[0]] };
  const legacy = { expandedNodeIds: [branch.id + ":horizon-long"],
    collapsedNodeIds: [branch.id + ":horizon-short"] };
  const restored = restorePersonalTaskCollapsedIds(shared, [], legacy);
  assert.equal(restored.has(shared.id), false);
  assert.equal(restored.has(branch.id), false);
  assert.equal(restored.has(shared.children[1].id), true);
  const saved = capturePersonalTaskCollapseState(shared, restored);
  const next = JSON.parse(JSON.stringify(shared).replaceAll("2026-10:2026-10-20", "2026-11:2026-11-02"));
  const nextRestored = restorePersonalTaskCollapsedIds(next, [], saved);
  assert.equal(nextRestored.has(next.children[0].id), false);
  assert.equal(nextRestored.has(next.children[1].id), true);
});

test("assignment source folding migrates legacy status and horizon suffixes", () => {
  const sourceId = "todo-timeline:category:2026-11:2026-11-02:source:company";
  const tree = { id: "incoming", timelinePersonalTaskRoot: true, timelineIncomingGroup: true,
    children: [{ id: sourceId, children: [{ id: "task" }] }] };
  const restored = restorePersonalTaskCollapsedIds(tree, [], {
    expandedNodeIds: [sourceId.replace("2026-11:2026-11-02", "2026-10:2026-10-20") + ":tasks-active:horizon-short"],
    collapsedNodeIds: [sourceId + ":tasks-archived:horizon-long"],
  });
  assert.equal(restored.has(sourceId), false);
});
