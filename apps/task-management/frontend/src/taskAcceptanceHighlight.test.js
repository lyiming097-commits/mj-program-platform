import test from "node:test";
import assert from "node:assert/strict";
import { computed } from "vue";
import { createTaskAcceptanceHighlights } from "./taskAcceptanceHighlight.js";
import { materializeMap, mapPositionId } from "./taskMapDocument.js";
import { viewBoardTasks } from "./taskViewBoard.js";

const personalMap = "11111111-1111-4111-8111-111111111111";
const departmentMap = "22222222-2222-4222-8222-222222222222";
const receipt = (mapId = personalMap, nodeIds = ["accepted"]) => ({ changed: true, mapId, nodeIds });
const occurrence = (mapId = personalMap, nodeId = "accepted") => ({ mapId, documentNodeId: nodeId, taskId: "42" });

function clock() {
  let now = 0, nextId = 0;
  const pending = new Map(), scheduled = [], cancelled = [];
  return {
    pending, scheduled, cancelled, duration: 3000,
    schedule(callback, delay) {
      const id = ++nextId;
      pending.set(id, { callback, deadline: now + delay });
      scheduled.push({ id, delay });
      return id;
    },
    cancel(id) { cancelled.push(id); pending.delete(id); },
    advance(ms) {
      now += ms;
      for (const [id, timer] of pending) {
        if (timer.deadline <= now) { pending.delete(id); timer.callback(); }
      }
    },
  };
}

test("only newly inserted saved positions highlight, never all copies of a task", () => {
  const timing = clock(), state = createTaskAcceptanceHighlights(timing);
  const target = Object.freeze(occurrence());
  const placement = Object.freeze({ ...receipt(), nodeIds: Object.freeze(["accepted"]) });
  assert.equal(state.highlight(placement), true);
  assert.equal(state.isHighlighted(target), true);
  for (const node of [occurrence(personalMap, "older-copy"), occurrence(departmentMap),
    { id: "42", taskId: "42" }, { id: "pool:42", taskId: "42" },
    { id: "archive:42", taskId: "42" }, { id: "outgoing:42", taskId: "42" },
    { mapId: personalMap }, { documentNodeId: "accepted" }]) {
    assert.equal(state.isHighlighted(node), false, JSON.stringify(node));
  }
  for (const invalid of [undefined, null, {}, { ...receipt(), changed: false },
    { ...receipt(), changed: "true" }, { ...receipt(), mapId: "" },
    { ...receipt(), nodeIds: "accepted" }, receipt(personalMap, []), receipt(personalMap, [null, ""])]) {
    assert.equal(state.highlight(invalid), false);
  }
  assert.equal(timing.scheduled.length, 1);
  state.clear();
});

test("department materialized nodes preserve exact identity across rendering prefixes", () => {
  const state = createTaskAcceptanceHighlights(clock());
  const { nodes } = materializeMap({ id: departmentMap, scope: "department", departmentId: "7",
    tasks: [{ id: "42", isTask: true }], document: { rootId: "root", nodes: [
      { id: "root", type: "text" },
      { id: "accepted", parentId: "root", type: "reference", taskId: "42" },
      { id: "older-copy", parentId: "root", type: "reference", taskId: "42" },
    ] } });
  state.highlight(receipt(departmentMap));
  assert.equal(state.isHighlighted(nodes[0]), true);
  assert.equal(state.isHighlighted(nodes[1]), false);
  const id = mapPositionId(departmentMap, "accepted");
  for (const field of ["id", "nodeId", "sourceId"]) {
    assert.equal(state.isHighlighted({ [field]: `task:${id}` }), true, field);
  }
  assert.equal(state.isHighlighted({ id: `mind${id}` }), false);
  assert.equal(state.isHighlighted({ id: `${id}-different` }), false);
  state.clear();
});

test("personal daily and collection cards resolve real positions through timeline fields", () => {
  const state = createTaskAcceptanceHighlights(clock());
  const id = mapPositionId(personalMap, "accepted");
  state.highlight(receipt());
  for (const day of ["2026-11-25", "0001-01-01"]) {
    const nodeId = `todo-timeline:${day.slice(0, 7)}:${day}:node:${id}`;
    assert.equal(state.isHighlighted({ id: `task:${nodeId}`, sourceId: `task:${nodeId}` }), true);
    assert.equal(state.isHighlighted({ id: "42", taskId: "42", nodeId }), true);
  }
  for (const field of ["timelineNodeId", "timelineCategoryId", "timelineSourceId"]) {
    assert.equal(state.isHighlighted({ id: "42", [field]: id }), true, field);
  }
  // A parent category is not the task occurrence itself.
  assert.equal(state.isHighlighted({ id: "42", todoTimelineCategoryId: id }), false);
  assert.equal(state.isHighlighted({ timelineNodeId: mapPositionId(departmentMap, "accepted") }), false);
  state.clear();
});

test("merged list cards highlight only when their actual occurrence set includes the new reference", () => {
  const state = createTaskAcceptanceHighlights(clock());
  const task = nodeId => ({ id: `task:${mapPositionId(personalMap, nodeId)}`,
    taskId: "42", kind: "task", isTask: true, children: [] });
  const root = { children: [task("older-copy"), task("accepted")] };
  const [merged] = viewBoardTasks(root);
  assert.equal(merged.viewOccurrenceIds.length, 2);
  assert.equal(merged.id, root.children[0].id);
  state.highlight(receipt());
  assert.equal(state.isHighlighted(merged), true);
  assert.equal(state.isHighlighted(viewBoardTasks({ children: [task("older-copy")] })[0]), false);
  assert.equal(state.isHighlighted({ taskId: "42", viewOccurrenceIds: [mapPositionId(departmentMap, "accepted")] }), false);
  assert.equal(state.isHighlighted({ taskId: "42", viewOccurrenceIds: mapPositionId(personalMap, "accepted") }), false);
  state.clear();
});

test("highlight reacts immediately and disappears exactly three seconds after insertion", () => {
  const timing = clock(), state = createTaskAcceptanceHighlights(timing);
  const highlighted = computed(() => state.isHighlighted(occurrence()));
  assert.equal(highlighted.value, false);
  state.highlight(receipt());
  assert.equal(highlighted.value, true);
  assert.equal(timing.scheduled[0].delay, 3000);
  timing.advance(2999);
  assert.equal(highlighted.value, true);
  timing.advance(1);
  assert.equal(highlighted.value, false);
  assert.equal(timing.pending.size, 0);
});

test("duplicate receipts neither restart the timer nor revive expired feedback", () => {
  const timing = clock(), state = createTaskAcceptanceHighlights(timing);
  assert.equal(state.highlight(receipt(personalMap, ["accepted", "accepted"])), true);
  assert.equal(timing.scheduled.length, 1);
  timing.advance(1500);
  assert.equal(state.highlight(receipt()), false);
  timing.advance(1500);
  assert.equal(state.isHighlighted(occurrence()), false);
  assert.equal(state.highlight(receipt()), false);
  // A busy workspace must retain replay protection beyond the first 100 nodes.
  assert.equal(state.highlight(receipt(personalMap, Array.from({ length: 101 }, (_, index) => `later-${index}`))), true);
  timing.advance(3000);
  assert.equal(state.highlight(receipt()), false);
  assert.equal(timing.scheduled.length, 102);
  assert.equal(timing.pending.size, 0);
});

test("separate insertions expire independently and overlapping receipts add only new positions", () => {
  const timing = clock(), state = createTaskAcceptanceHighlights(timing);
  state.highlight(receipt());
  timing.advance(2000);
  assert.equal(state.highlight(receipt(personalMap, ["accepted", "second", "second"])), true);
  state.highlight(receipt(departmentMap));
  assert.equal(timing.scheduled.length, 3);
  timing.advance(1000);
  assert.equal(state.isHighlighted(occurrence()), false);
  assert.equal(state.isHighlighted(occurrence(personalMap, "second")), true);
  assert.equal(state.isHighlighted(occurrence(departmentMap)), true);
  timing.advance(2000);
  assert.equal(state.isHighlighted(occurrence(personalMap, "second")), false);
  assert.equal(state.isHighlighted(occurrence(departmentMap)), false);
});

test("clear cancels every timer and resets feedback and receipt memory for the next session", () => {
  const timing = clock(), state = createTaskAcceptanceHighlights(timing);
  state.highlight(receipt(personalMap, ["accepted", "accepted", "second"]));
  state.highlight(receipt(departmentMap));
  timing.advance(1000);
  state.clear();
  assert.equal(timing.pending.size, 0);
  assert.deepEqual(timing.cancelled, [1, 2, 3]);
  assert.equal(state.isHighlighted(occurrence()), false);
  assert.equal(state.isHighlighted(occurrence(personalMap, "second")), false);
  assert.equal(state.isHighlighted(occurrence(departmentMap)), false);
  assert.equal(state.isHighlighted(null), false);
  assert.equal(state.isHighlighted(), false);
  state.clear();
  assert.deepEqual(timing.cancelled, [1, 2, 3]);
  assert.equal(state.highlight(receipt()), true);
  timing.advance(2000);
  assert.equal(state.isHighlighted(occurrence()), true);
  timing.advance(1000);
  assert.equal(state.isHighlighted(occurrence()), false);
});

test("authorized acceptance location glows for six seconds including reused positions", () => {
  const timing = clock();
  delete timing.duration;
  const state = createTaskAcceptanceHighlights(timing);
  assert.equal(state.reveal({ taskId: "42" }), false);
  state.highlight(receipt());
  assert.equal(timing.scheduled[0].delay, 6000);
  timing.advance(6000);
  assert.equal(state.isHighlighted(occurrence()), false);
  assert.equal(state.highlight(receipt()), false, "server replay stays silent");
  assert.equal(state.reveal(occurrence(personalMap, "older-copy")), true);
  assert.equal(state.isHighlighted(occurrence(personalMap, "older-copy")), true);
  assert.equal(state.reveal(occurrence()), true);
  timing.advance(5000);
  assert.equal(state.isHighlighted(occurrence()), true);
  state.reveal(occurrence());
  timing.advance(1000);
  assert.equal(state.isHighlighted(occurrence()), true, "the replaced timer cannot extinguish the located node");
  timing.advance(5000);
  assert.equal(state.isHighlighted(occurrence()), false);
  state.clear();
  assert.equal(state.isHighlighted(occurrence()), false);
});
