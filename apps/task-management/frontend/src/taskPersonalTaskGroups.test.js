import assert from "node:assert/strict";
import test from "node:test";
import { groupPersonalTaskBranches, groupIncomingTaskBranches, groupPersonalTasksByHorizon, groupIncomingTasksByHorizon, personalTaskGroupMoveError, selectPersonalTaskArchiveGroup } from "./taskPersonalTaskGroups.js";

const task = (id, stage, children = []) => ({ id, kind: "task", workflowStage: stage,
  timelineEndDate: ["completed", "terminated"].includes(stage) ? "2026-10-20" : "", children });
const label = (id, children = []) => ({ id, kind: "category", children });
const group = (children) => groupPersonalTaskBranches({ id: "day", timelineDate: "2026-10-21", children }, "2026-10-21");
const ids = (root, index) => root.children[index].children.map((node) => node.id);

test("compact status selection counts tasks once across references and horizons, and preserves the complete tree", () => {
  const input = groupPersonalTasksByHorizon({ id: "day", title: "我的任务", timelineSelectionRoot: true,
    children: [label("project", [
      { ...task("original", "processing", [{ ...task("child", "completed"), taskId: "2", planningHorizon: "long" }]), taskId: "1" },
      { ...task("reference", "processing"), taskId: "1" },
    ]), label("pure"), { ...task("archived", "completed"), taskId: "3" }] }, "2026-10-21");
  const before = structuredClone(input);
  const active = selectPersonalTaskArchiveGroup(input);
  assert.deepEqual(active.timelineTaskGroupOptions.map(({ value, count }) => [value, count]), [["active", 2], ["archived", 1]]);
  assert.equal(active.id, "day:tasks-active", "actions retain the real display group's identity");
  assert.deepEqual(active.children.map((node) => node.title), ["短期任务", "长期任务"]);
  assert.equal(active.children[0].children[0].children[0].children[0].taskId, "2", "completed descendants remain carried");
  const archived = selectPersonalTaskArchiveGroup(input, "archived");
  assert.equal(archived.id, "day:tasks-archived");
  assert.equal(archived.canCreateTask, false);
  assert.equal(archived.children[0].children[0].taskId, "3");
  assert.deepEqual(input, before, "selection never removes hidden groups or their folding identities");
});

test("whole branches archive only when they contain tasks and every descendant task ended before today", () => {
  const input = [
    task("open-parent", "processing", [task("done-child", "completed")]),
    task("done-parent", "completed", [label("path", [task("deep-open", "processing")])]),
    label("pure", [label("nested")]),
    label("finished", [task("completed", "completed"), task("terminated", "terminated")]),
    task("pending", "pending_confirmation"),
    task("future", "processing"),
    { ...task("label-presentation", "completed"), displayType: "label" },
  ];
  const snapshot = structuredClone(input);
  const result = group(input);
  assert.deepEqual(ids(result, 0), ["open-parent", "done-parent", "pure", "pending", "future", "label-presentation"]);
  assert.deepEqual(ids(result, 1), ["finished"]);
  assert.equal(result.children[0].children[1].children[0].children[0].timelineTaskGroup, "active");
  assert.deepEqual(input, snapshot, "classification does not mutate the business tree");
});

test("restart, conversion, deletion and reparenting recompute groups without splitting branches", () => {
  const branch = label("branch", [task("1", "completed"), label("nested", [task("2", "completed")])]);
  assert.deepEqual(ids(group([branch]), 1), ["branch"]);
  branch.children[1].children[0].workflowStage = "processing";
  assert.deepEqual(ids(group([branch]), 0), ["branch"]);
  assert.equal(group([branch]).children[0].children[0].children[0].id, "1", "completed sibling remains in the branch");
  branch.children.pop();
  assert.deepEqual(ids(group([branch]), 1), ["branch"]);
  branch.children[0] = label("1");
  assert.deepEqual(ids(group([branch]), 0), ["branch"], "converting the last task leaves a pure label tree active");
  branch.children.push(task("3", "processing"));
  const archived = label("archived", [task("4", "completed")]);
  assert.deepEqual(ids(group([branch, archived]), 1), ["archived"]);
  branch.children.push(archived.children.pop());
  assert.deepEqual(ids(group([branch, archived]), 1), [], "removing its final task makes a branch active again");
});

test("references use shared task state, while different top-level branches stay independent", () => {
  const state = task("content", "completed");
  const project = () => group([label("original-path", [{ ...state, id: "original" }]),
    label("reference-path", [{ ...state, id: "reference" }, task("unfinished", "processing")])]);
  assert.deepEqual(ids(project(), 1), ["original-path"]);
  assert.deepEqual(ids(project(), 0), ["reference-path"]);
  state.workflowStage = "processing";
  assert.deepEqual(ids(project(), 1), []);
});

test("fixed display groups cannot be used to move nodes across archive boundaries", () => {
  const result = group([task("open", "processing"), task("done", "completed")]);
  const [active, archived] = result.children;
  const open = active.children[0], done = archived.children[0];
  assert.equal(personalTaskGroupMoveError([open], active), "");
  assert.equal(personalTaskGroupMoveError([done], archived), "");
  assert.match(personalTaskGroupMoveError([open], archived), /不能跨组移动/);
  assert.match(personalTaskGroupMoveError([open, done], open), /不能跨组移动/);
  assert.match(personalTaskGroupMoveError([open], result), /具体位置/);
  assert.equal(personalTaskGroupMoveError([open], { timelineType: "day" }), "", "date projection rules stay separate");
});

test("incoming tasks split within each source while retaining source order, branch structure and readonly groups", () => {
  const source = (id, children) => ({ ...label(id, children), sourceId: id, timelineIncomingGroup: true });
  const input = { id: "incoming", timelineIncomingGroup: true, children: [
    source("company", [task("open", "processing"), task("done", "completed"), task("stopped", "terminated")]),
    source("department", [task("done-parent", "completed", [task("open-child", "processing")])]),
    source("person", [task("pending", "pending_confirmation"), task("done-person", "completed")]),
  ] };
  const snapshot = structuredClone(input);
  const result = groupIncomingTaskBranches(input, "2026-10-21");
  const [active, archived] = result.children;
  assert.deepEqual(active.children.map((node) => node.children.map((child) => child.id)),
    [["open"], ["done-parent"], ["pending"]]);
  assert.deepEqual(archived.children.map((node) => node.children.map((child) => child.id)),
    [["done", "stopped"], ["done-person"]]);
  assert.equal(active.children[1].children[0].children[0].id, "open-child", "task branches stay intact");
  const all = [];
  const visit = (node) => { all.push(node); node.children?.forEach(visit); };
  visit(result);
  assert.equal(new Set(all.map((node) => node.id)).size, all.length, "split source containers have unique IDs");
  for (const group of result.children) {
    assert.equal(group.timelineIncomingGroup, true);
    assert.equal(group.canCreateCategory, false);
    assert.equal(group.canCreateTask, false);
  }
  assert.deepEqual(input, snapshot);
});

test("incoming completion and restart regroup the same task identity without retaining empty sources", () => {
  const branch = task("same-position", "processing");
  const input = { id: "incoming", timelineIncomingGroup: true,
    children: [{ id: "source", timelineIncomingGroup: true, children: [branch] }] };
  const project = (today = "2026-10-21") => groupIncomingTaskBranches(input, today);
  const activeSourceId = project().children[0].children[0].id;
  branch.workflowStage = "completed";
  branch.timelineEndDate = "2026-10-21";
  assert.equal(project().children[0].children[0].id, activeSourceId, "completion day retains its source and group");
  const archived = project("2026-10-22");
  assert.equal(archived.children[0].children.length, 0);
  assert.equal(archived.children[1].children[0].children[0].id, "same-position");
  branch.workflowStage = "processing";
  assert.equal(project("2026-10-22").children[0].children[0].id, activeSourceId);
  assert.equal(project("2026-10-22").children[1].children.length, 0);
  assert.deepEqual(groupIncomingTaskBranches({ ...input, children: [] }, "2026-10-21").children.map((node) => node.children), [[], []]);
});

test("completion and termination dates must be valid and strictly earlier than real today", () => {
  for (const stage of ["completed", "terminated"]) {
    const children = ["2026-10-20", "2026-10-21", "2026-10-22", "", undefined, "2026-02-30"].map((date, i) =>
      ({ ...task(String(i), stage), timelineEndDate: date }));
    const root = { id: "root", timelineDate: "2027-01-01", children };
    const result = groupPersonalTaskBranches(root, "2026-10-21");
    assert.deepEqual(ids(result, 1), ["0"]);
    assert.deepEqual(ids(result, 0), ["1", "2", "3", "4", "5"]);
    root.timelineDate = "2020-01-01";
    assert.deepEqual(ids(groupPersonalTaskBranches(root, "2026-10-21"), 1), ["0"], "selection does not age tasks");
    assert.deepEqual(ids(groupPersonalTaskBranches(root, ""), 1), [], "unknown current date never archives");
  }
});

test("the newest end date in a deep branch defers the entire branch until the next day", () => {
  const child = { ...task("recent", "terminated"), timelineEndDate: "2026-12-31" };
  const root = { id: "root", children: [task("old-parent", "completed", [label("path", [child])]), label("pure")] };
  assert.deepEqual(ids(groupPersonalTaskBranches(root, "2026-12-31"), 0), ["old-parent", "pure"]);
  assert.deepEqual(ids(groupPersonalTaskBranches(root, "2027-01-01"), 1), ["old-parent"]);
  child.workflowStage = "pending_confirmation";
  assert.deepEqual(ids(groupPersonalTaskBranches(root, "2027-01-01"), 1), [], "old end date cannot archive a reopened round");
});

test("horizon filters only active task seeds and carries their ancestors and full subtrees", () => {
  const source = { id: "root", children: [
    label("path", [task("short", "processing", [task("long-child", "processing")]),
      task("long-sibling", "processing", [label("context", [task("short-grandchild", "processing")])])]),
    label("labels-only", [label("nested")]),
  ] };
  source.children[0].children[0].planningHorizon = "short";
  source.children[0].children[0].children[0].planningHorizon = "long";
  source.children[0].children[1].planningHorizon = "long";
  source.children[0].children[1].children[0].children[0].planningHorizon = "short";
  const original = structuredClone(source);
  const result = groupPersonalTasksByHorizon(source, "2026-10-21");
  const [short, long] = result.children[0].children;
  assert.deepEqual([short.title, long.title], ["短期任务", "长期任务"]);
  assert.deepEqual(short.children.map((node) => node.id), ["path:horizon-short", "labels-only:horizon-short"]);
  assert.deepEqual(short.children[0].children.map((node) => node.id),
    ["short:horizon-short", "long-sibling:horizon-short"], "the short grandchild carries only its parent path");
  assert.equal(short.children[0].children[0].children[0].id, "long-child:horizon-short",
    "a short seed carries even a long descendant");
  assert.deepEqual(long.children[0].children.map((node) => node.id),
    ["short:horizon-long", "long-sibling:horizon-long"], "the long child carries its short parent path");
  assert.equal(long.children[0].children[0].children[0].id, "long-child:horizon-long");
  assert.equal(result.children[1].children.length, 2, "archive contains only the original short and long branches");
  assert.deepEqual(source, original, "display grouping never mutates the shared tree");
});

test("incoming and outgoing source folders stay inside each horizon group", () => {
  const short = task("short", "processing");
  const long = { ...task("long", "processing"), planningHorizon: "long" };
  const source = { id: "incoming", timelineIncomingGroup: true, children: [
    { ...label("department", [short, long]), timelineIncomingGroup: true },
  ] };
  const result = groupIncomingTasksByHorizon(source, "2026-10-21");
  const [shortGroup, longGroup] = result.children[0].children;
  assert.equal(shortGroup.children[0].children[0].id, "short:horizon-short");
  assert.equal(longGroup.children[0].children[0].id, "long:horizon-long");
  assert.equal(shortGroup.children[0].id, "department:tasks-active:horizon-short");
  assert.equal(shortGroup.canCreateTask, false);
  assert.equal(longGroup.canCreateTask, false);
});
