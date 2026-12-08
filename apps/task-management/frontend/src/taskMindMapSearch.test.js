import assert from "node:assert/strict";
import test from "node:test";

import {
  findMindMapSearchResults,
  mindMapSearchTokens,
  nextMindMapSearchResultId,
  taskMatchesMindMapSearch,
  taskMindMapSearchText,
  projectMindMapSearchPaths,
} from "./taskMindMapSearch.js";

const task = {
  content: "准备采购合同",
  detailText: "核对交付条款并上传盖章版本",
  assigneeUserNames: ["江颂扬"],
  originUserName: "朱倩",
  recipients: [{ type: "employee", id: "2", name: "小明" }],
};

test("matches title, detail and people with normalized substring search", () => {
  assert.equal(taskMatchesMindMapSearch(task, "采购"), true);
  assert.equal(taskMatchesMindMapSearch(task, "交付"), true);
  assert.equal(taskMatchesMindMapSearch(task, "颂扬"), true);
  assert.equal(taskMatchesMindMapSearch(task, "朱倩"), true);
  assert.equal(taskMatchesMindMapSearch(task, "不存在"), false);
});

test("treats whitespace-separated terms as a mixed-field AND search", () => {
  assert.deepEqual(mindMapSearchTokens(" 采购　江颂扬 "), ["采购", "江颂扬"]);
  assert.equal(taskMatchesMindMapSearch(task, "采购 江颂扬"), true);
  assert.equal(taskMatchesMindMapSearch(task, "采购 不存在"), false);
});

test("does not expose private detail or people from a projection context", () => {
  const context = { ...task, detailsRedacted: true };
  assert.equal(taskMindMapSearchText(context), "准备采购合同");
  assert.equal(taskMatchesMindMapSearch(context, "采购"), true);
  assert.equal(taskMatchesMindMapSearch(context, "交付"), false);
  assert.equal(taskMatchesMindMapSearch(context, "江颂扬"), false);
});

test("department-origin tasks still match initiator and creator people", () => {
  const departmentTask = {
    ...task,
    originScope: "department",
    originDepartmentName: "采购部",
    createdByName: "小红",
  };
  assert.equal(taskMatchesMindMapSearch(departmentTask, "采购部 朱倩 小红"), true);
  assert.equal(taskMatchesMindMapSearch({ content: "ＡＰＩ版本" }, "api"), true);
});

test("searches fixed roots, categories and projection group titles, not ACL labels", () => {
  const root = {
    id: "forest",
    hidden: true,
    kind: "map",
    title: "采购隐藏根",
    children: [{
      id: "company",
      fixedRoot: true,
      kind: "map",
      title: "采购公司",
      children: [{
        id: "department-projection:7",
        fixedRoot: true,
        projectionGroup: true,
        kind: "map",
        title: "采购部",
        children: [{
          id: "category:1",
          kind: "category",
          name: "采购标签",
          note: "管理权限",
          permissionUserNames: ["张三"],
          children: [],
        }],
      }],
    }],
  };
  assert.deepEqual(findMindMapSearchResults(root, "采购"), [
    { nodeId: "company", ancestorIds: [], title: "采购公司", kind: "map" },
    {
      nodeId: "department-projection:7",
      ancestorIds: ["company"],
      title: "采购部",
      kind: "map",
    },
    {
      nodeId: "category:1",
      ancestorIds: ["company", "department-projection:7"],
      title: "采购标签",
      kind: "category",
    },
  ]);
  assert.deepEqual(findMindMapSearchResults(root, "张三"), []);
  assert.deepEqual(findMindMapSearchResults(root, "管理权限"), []);
  assert.deepEqual(findMindMapSearchResults(root, "隐藏根"), []);
});

test("excludes quick-create entries and finds collapsed descendants with visible ancestors", () => {
  const root = {
    id: "forest",
    hidden: true,
    children: [{
      id: "company",
      kind: "map",
      title: "公司",
      collapsed: true,
      children: [{
        id: "category:1",
        kind: "category",
        title: "标签",
        collapsed: true,
        children: [
          { id: "draft", quickCreate: true, kind: "task", content: "合同草稿" },
          { id: "layout-task", sourceId: "task:101", kind: "task", content: "准备合同" },
        ],
      }],
    }],
  };
  assert.deepEqual(findMindMapSearchResults(root, "合同"), [{
    nodeId: "task:101",
    ancestorIds: ["company", "category:1"],
    title: "准备合同",
    kind: "task",
  }]);
});

test("counts each repeated task occurrence and matches shared authorized details", () => {
  const root = {
    id: "company",
    kind: "map",
    title: "公司",
    children: [
      {
        id: "task:101",
        taskId: "23",
        kind: "task",
        title: task.content,
        detailsRedacted: true,
        children: [],
      },
      {
        id: "category:1",
        kind: "category",
        title: "标签",
        children: [{
          id: "task:205",
          entityId: "23",
          kind: "task",
          title: task.content,
          isProjectionContext: true,
        }],
      },
    ],
  };
  assert.deepEqual(findMindMapSearchResults(root, ["交付", "颂扬"], new Map([["23", task]])), [
    { nodeId: "task:101", ancestorIds: ["company"], title: task.content, kind: "task" },
    {
      nodeId: "task:205",
      ancestorIds: ["company", "category:1"],
      title: task.content,
      kind: "task",
    },
  ]);
});

test("redacted-only canonical tasks cannot match hidden detail or personnel", () => {
  const root = {
    id: "task:101",
    taskId: "23",
    kind: "task",
    title: task.content,
    detailText: task.detailText,
    children: [],
  };
  const redactedTasks = new Map([["23", { ...task, detailsRedacted: true }]]);
  assert.deepEqual(findMindMapSearchResults(root, "交付", redactedTasks), []);
  assert.deepEqual(findMindMapSearchResults(root, "江颂扬", redactedTasks), []);
  assert.equal(findMindMapSearchResults(root, "合同", redactedTasks).length, 1);
  assert.deepEqual(findMindMapSearchResults({ ...root, isProjectionContext: true }, "交付"), []);
});

test("excludes unavailable future dates and their descendants from search navigation", () => {
  const root = { id: "calendar", title: "日历", children: [
    { id: "today", title: "星期六", children: [{ id: "today-label", kind: "category", title: "日程" }] },
    { id: "tomorrow", title: "星期日", timelineUnavailable: true,
      children: [{ id: "future-label", kind: "category", title: "日程" }] },
  ] };
  assert.deepEqual(findMindMapSearchResults(root, "日程").map((result) => result.nodeId), ["today-label"]);
  assert.deepEqual(findMindMapSearchResults(root, "星期日"), []);
});

test("handles empty searches, missing trees and no matching content", () => {
  const root = { id: "company", kind: "map", title: "公司" };
  assert.deepEqual(findMindMapSearchResults(root, " 　"), []);
  assert.deepEqual(findMindMapSearchResults(null, "公司"), []);
  assert.deepEqual(findMindMapSearchResults(root, "不存在"), []);
});

test("previous and next search navigation loops and handles stale selection", () => {
  const results = [{ nodeId: "a" }, { nodeId: "b" }, { nodeId: "c" }];
  assert.equal(nextMindMapSearchResultId(results, "a"), "b");
  assert.equal(nextMindMapSearchResultId(results, "c"), "a");
  assert.equal(nextMindMapSearchResultId(results, "a", -1), "c");
  assert.equal(nextMindMapSearchResultId(results, "b", -1), "a");
  assert.equal(nextMindMapSearchResultId(results, "stale"), "a");
  assert.equal(nextMindMapSearchResultId(results, "stale", -1), "c");
  assert.equal(nextMindMapSearchResultId([], "a"), "");
  assert.equal(nextMindMapSearchResultId(null, "a"), "");
  assert.equal(nextMindMapSearchResultId([{ nodeId: "a" }], "a", -1), "a");
});

test("search projection retains the union of paths without mutating the original or adding unrelated children", () => {
  const root = { id: "root", hidden: true, children: [{ id: "company", children: [
    { id: "group", children: [{ id: "a", children: [{ id: "a-child" }] }, { id: "b" }, { id: "other" }] },
    { id: "unrelated", children: [{ id: "elsewhere" }] },
  ] }] };
  const original = JSON.stringify(root);
  const matches = ["a", "b"].map(nodeId => ({ nodeId, ancestorIds: ["company", "group"] }));
  const projected = projectMindMapSearchPaths(root, matches);
  assert.deepEqual(projected.children[0].children.map(node => node.id), ["group"]);
  assert.deepEqual(projected.children[0].children[0].children.map(node => node.id), ["a", "b"]);
  assert.deepEqual(projected.children[0].children[0].children[0].children, []);
  assert.equal(JSON.stringify(root), original);
  assert.deepEqual(projectMindMapSearchPaths(root, []).children, []);
  const editing = projectMindMapSearchPaths(root, [], ['a-child']);
  assert.equal(editing.children[0].children[0].children[0].children[0].id, 'a-child',
    'an active blank draft and its ancestors remain available during path search');
  assert.deepEqual(editing.children[0].children[0].children.map(node => node.id), ['a']);
});

test("search preserves list rendering and its complete filter choices while projecting matched paths", () => {
  const root = { id: "company", taskViewMode: "list", children: [{ id: "view-board:company", viewTaskBoard: true,
    viewTasks: [{ id: "task:a", viewOccurrenceIds: ["task:a", "task:ref-a"] }, { id: "task:b" }],
    children: [{ id: "text", children: [{ id: "task:a" }, { id: "task:b" }] }] }] };
  const result = projectMindMapSearchPaths(root, [{ nodeId: "task:ref-a", ancestorIds: ["company"] }]);
  assert.equal(result.taskViewMode, "list");
  assert.equal(result.children[0].viewTasks.length, 1);
  assert.equal(result.children[0].allViewTasks.length, 2);
  const textResult = projectMindMapSearchPaths(root, [{ nodeId: "text", ancestorIds: ["company"] }]);
  assert.equal(textResult.children[0].viewTasks.length, 0, "matching a label does not include all its descendants");
});

test("text stored through a task-shaped document adapter remains a label search result", () => {
  const [result] = findMindMapSearchResults({ id: "label", kind: "task", displayType: "label", isTask: false,
    title: "一级分组" }, "一级分组");
  assert.equal(result.kind, "category");
});
