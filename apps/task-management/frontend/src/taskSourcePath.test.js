import assert from "node:assert/strict";
import test from "node:test";
import { createTaskSourcePathLoader, taskMapSourcePath } from "./taskSourcePath.js";

const task = { id: "1", content: "目标任务", version: 1, canViewDetails: true };
const label = text => ({ type: "text", text });
const taskSegment = text => ({ type: "task", text });
const map = () => ({ id: "map-1", kind: "tree", tasks: [task],
  document: { rootId: "root", nodes: [
    { id: "root", type: "text", text: "公司任务", parentId: "" },
    { id: "ref", type: "reference", taskId: "1", parentId: "root" },
    { id: "group", type: "text", text: "项目分支", parentId: "root" },
    { id: "original", type: "task", taskId: "1", parentId: "group" },
  ] } });

test("source path includes the root and original task, follows moves and protects unreadable ancestors", () => {
  const source = map();
  assert.deepEqual(taskMapSourcePath(source, "1"), [label("公司任务"), label("项目分支"), taskSegment("目标任务")]);
  source.document.nodes[2] = { id: "group", type: "reference", taskId: "secret", parentId: "root" };
  source.tasks.push({ id: "secret", content: "不可泄露的任务", canViewDetails: false });
  assert.deepEqual(taskMapSourcePath(source, "1"), [label("公司任务"), taskSegment("无权查看的任务"), taskSegment("目标任务")]);
  source.document.nodes[3].parentId = "root";
  assert.deepEqual(taskMapSourcePath(source, "1", [{ ...task, content: "最新任务", version: 2 }]), [label("公司任务"), taskSegment("最新任务")]);
  source.document.nodes[3].parentId = "missing";
  assert.deepEqual(taskMapSourcePath(source, "1"), [], "an incomplete path is never presented as complete");
  source.document.nodes[3].parentId = "original";
  assert.deepEqual(taskMapSourcePath(source, "1"), []);
});

test("local paths need no API request, while concurrent remote hovers share reads and recheck later", async () => {
  let state = { taskMapDocuments: [map()], tasks: [task] };
  let detailReads = 0, mapReads = 0;
  const load = createTaskSourcePathLoader({ workspace: () => state, contextKey: () => "user:view:revision",
    getTask: async () => { detailReads++; return { item: { ...task, originalPosition: { documentId: "map-1" } } }; },
    getMap: async () => { mapReads++; return { item: map() }; } });
  assert.equal(detailReads, 0);
  const expectedPath = [label("公司任务"), label("项目分支"), taskSegment("目标任务")];
  assert.deepEqual(await load(task), expectedPath);
  assert.equal(mapReads + detailReads, 0);
  state = {};
  assert.deepEqual(await Promise.all([load(task), load(task)]), [expectedPath, expectedPath]);
  assert.equal(detailReads, 1); assert.equal(mapReads, 1);
  await load(task);
  assert.equal(detailReads, 2, "completed reads are not a stale permission cache");
});

test("unreadable targets and stale contexts cannot expose a remote document path", async () => {
  let context = "user-a", finish, mapReads = 0;
  const load = createTaskSourcePathLoader({ workspace: () => ({}), contextKey: () => context,
    getTask: () => new Promise(resolve => { finish = resolve; }),
    getMap: async () => { mapReads++; return { item: map() }; } });
  await assert.rejects(load({ ...task, detailsRedacted: true }));
  const request = load(task);
  context = "user-b";
  finish({ item: { ...task, originalPosition: { documentId: "map-1" } } });
  await assert.rejects(request, /视图已变化/);
  assert.equal(mapReads, 0);
});

test("remote paths only use the authorized original document and never fall back to a reference", async () => {
  const source = map();
  source.document.nodes = source.document.nodes.filter(row => row.id !== "original");
  const load = createTaskSourcePathLoader({ workspace: () => ({ taskMapDocuments: [source] }), contextKey: () => "ctx",
    getTask: async () => ({ item: { ...task, originalPosition: { documentId: "map-1" } } }),
    getMap: async () => ({ item: source }) });
  await assert.rejects(load(task), /暂无可查看/);
});

test("nested task and label types remain distinct even when titles contain path markers", () => {
  const source = map();
  source.document.nodes[2].parentId = "parent";
  source.document.nodes.push({ id: "parent", type: "task", taskId: "parent-task", parentId: "root" });
  source.document.nodes[2].text = "项目 > 分支";
  source.tasks.push({ id: "parent-task", content: "父任务 >>\n第二行", canViewDetails: true });
  assert.deepEqual(taskMapSourcePath(source, "1"), [label("公司任务"), taskSegment("父任务 >> 第二行"),
    label("项目 > 分支"), taskSegment("目标任务")]);
});
