import test from "node:test";
import assert from "node:assert/strict";
import { materializeWorkspace, mapWriteContext, mapCommandRequest, adaptMapResponse, mapPositionId,
  personalConversionDocuments, advanceMapClipboard } from "./taskMapDocument.js";

const id = "11111111-1111-4111-8111-111111111111";
const doc = (kind = "tree", nodes = []) => ({ id, kind, scope: "person", ownerUserId: "me", revision: 3,
  effectiveDate: "2026-11-19", canManage: true, document: { schemaVersion: 1, rootId: "root", nodes: [
    { id: "root", parentId: "", type: "text", text: "根" }, ...nodes] }, nodeCapabilities: {
    a: { canEditText: true, canMoveNode: true }, b: { canEditTask: true, canMoveNode: true }, c: { canMoveNode: true } } });

test("document rendering shares business task identity without replacing it with a placeholder", () => {
  const map = doc("tree", [{ id: "a", parentId: "root", type: "text", text: "文字" },
    { id: "b", parentId: "a", type: "task", taskId: "8" },
    { id: "c", parentId: "root", type: "reference", taskId: "8" }]);
  const result = materializeWorkspace({ documentStorageVersion: 1, taskMapDocuments: [map],
    tasks: [{ id: "8", content: "共享任务", isTask: true, version: 6 }] });
  assert.equal(result.tasks.filter(row => row.isTask).length, 1);
  assert.equal(result.tasks.find(row => row.id === "8").content, "共享任务");
  assert.equal(result.nodes[1].parentNodeId, mapPositionId(id, "a"));
  assert.equal(result.nodes[1].isOriginal, true);
  assert.equal(result.nodes[2].isReference, true);
});

test("memo is separately stored and only adapted into the collection renderer", () => {
  const memo = doc("memo", [{ id: "a", parentId: "root", type: "text", text: "笔记" }]);
  const result = materializeWorkspace({ documentStorageVersion: 1, taskMapDocuments: [memo] });
  assert.deepEqual(result.todoTimelineVersions, []);
  assert.equal(result.personalCollectionVersions[0].categories[0].defaultRole, "memo");
  assert.equal(memo.document.nodes[1].parentId, "root");
});

test("a protected accepted reference remains movable without regaining conversion permission", () => {
  const map = doc("tree", [{ id: "c", parentId: "root", type: "reference", taskId: "8" }]);
  map.nodeCapabilities.c = { canMoveNode: true, canRemoveNode: false, canConvertNode: false,
    removalBlockedReason: "最后一个接收位置", canDeleteBranch: false, deleteBranchBlockedReason: "分支包含最后接收位置" };
  const result = materializeWorkspace({ documentStorageVersion: 1, taskMapDocuments: [map],
    tasks: [{ id: "8", content: "已接收任务", isTask: true, version: 1 }] });
  assert.equal(result.nodes[0].canMoveNode, true);
  assert.equal(result.nodes[0].canRemoveNode, false);
  assert.equal(result.nodes[0].canConvertNode, false);
  assert.equal(result.nodes[0].removalBlockedReason, "最后一个接收位置");
});

test("all dated occurrences use the newest authorized summary regardless of document order", () => {
  const early = doc("daily", [{ id: "a", parentId: "root", type: "reference", taskId: "8" }]);
  early.tasks = [{ id: "8", content: "旧标题", version: 2, isTask: true }];
  const later = { ...doc("daily", [{ id: "b", parentId: "root", type: "task", taskId: "8" }]),
    id: "22222222-2222-4222-8222-222222222222", effectiveDate: "2026-11-20",
    tasks: [{ id: "8", content: "新标题", version: 3, isTask: true }] };
  for (const maps of [[early, later], [later, early]]) {
    const result = materializeWorkspace({ documentStorageVersion: 1, taskMapDocuments: maps });
    assert.deepEqual(result.todoTimelineVersions.map(row => row.categories[0].name), ["新标题", "新标题"]);
    assert.equal(result.tasks.length, 1);
    assert.equal(result.tasks[0].version, 3);
  }
});

test("projected documents retain their source namespace while using the authorized viewing scope", () => {
  for (const projectionScope of ["others", "department"]) {
    const map = { ...doc("tree", [{ id: "a", parentId: "root", type: "text", text: "授权路径" }]), projectionScope };
    const result = materializeWorkspace({ documentStorageVersion: 1, taskMapDocuments: [map] });
    assert.deepEqual(result.nodes[0].viewScopes, [projectionScope]);
    assert.deepEqual(result.nodes[0].directViewScopes, [projectionScope]);
    assert.equal(result.nodes[0].treeScope, "person");
    assert.equal(result.nodes[0].treeUserId, "me");
    assert.equal(result.nodes[0].projectionRootId, "scope-root:personal");
  }
});

test("command versions belong to the caller pane, business edits keep their task endpoint", () => {
  const workspace = { documentStorageVersion: 1, taskMapDocuments: [doc()], tasks: [{ id: "8", isTask: true, version: 5 }], orgRevision: "9" };
  assert.deepEqual(mapWriteContext(workspace).mapVersions, { [id]: 3 });
  assert.equal(mapCommandRequest("updateTask", ["8", { content: "业务" }], workspace), null);
  const command = mapCommandRequest("updateTask", [`text:${id}:a`, { content: "文字" }], workspace);
  assert.equal(command.route, "task-maps");
  assert.deepEqual(command.payload.context.taskVersions, { "8": 5 });
});

test("text creation returns ephemeral renderer identity, not a business task id", () => {
  const response = adaptMapResponse({ mapId: id, nodeIds: ["a"], taskMapDocuments: [doc("tree",
    [{ id: "a", parentId: "root", type: "text", text: "新文字", version: 1 }])] }, "createTask", []);
  assert.equal(response.item.id, `text:${id}:a`);
  assert.equal(response.item.isTask, false);
  assert.equal(response.node.id, mapPositionId(id, "a"));
});

test("rematerializing a workspace never duplicates nodes or resurrects removed text", () => {
  const original = { documentStorageVersion: 1, taskMapDocuments: [doc("tree", [
    { id: "a", parentId: "root", type: "text", text: "文字" },
    { id: "b", parentId: "root", type: "task", taskId: "8" }])],
    tasks: [{ id: "8", content: "任务", isTask: true, version: 4 }] };
  const once = materializeWorkspace(original);
  assert.equal(materializeWorkspace(once).nodes.length, 2);
  const removed = materializeWorkspace({ ...once, taskMapDocuments: [doc("tree", [
    { id: "b", parentId: "root", type: "task", taskId: "8" }])] });
  assert.equal(removed.nodes.length, 1);
  assert.equal(removed.tasks.length, 1);
});

test("cross-pane commands retain observed source versions and current destination versions", () => {
  const source = "22222222-2222-4222-8222-222222222222";
  const workspace = { documentStorageVersion: 1, taskMapDocuments: [doc()], tasks: [], orgRevision: "4" };
  const request = mapCommandRequest("referenceAcrossViews", [{ sourceMapVersions: { [source]: 8, [id]: 1 },
    sourceTaskVersions: { "12": 9 }, sources: [{ id: mapPositionId(source, "a") }] }], workspace);
  assert.deepEqual(request.payload.context.mapVersions, { [source]: 8, [id]: 3 });
  assert.equal(request.payload.context.taskVersions["12"], 9);
});

test("conversion response preserves qualified occurrence identity for selection and refresh", () => {
  const position = mapPositionId(id, "a");
  const response = adaptMapResponse({ mapId: id, nodeIds: ["a"], taskMapDocuments: [doc("daily", [
    { id: "a", parentId: "root", type: "task", taskId: "8", version: 2 }])],
    tasks: [{ id: "8", isTask: true, version: 1 }] }, "actOnTodoTimelineNodes", [{ action: "convert",
      sources: [{ kind: "category", id: position }] }]);
  assert.equal(response.roots[0].id, position);
  assert.equal(response.roots[0].sourceId, position);
  assert.equal(response.reloadWorkspace, true);
  assert.equal(response.timelineVersion.mapId, id);
});

test("a conversion receipt must replace every current document affected by deleting an original", () => {
  const referenceId = "22222222-2222-4222-8222-222222222222";
  const original = doc("daily", [{ id: "a", parentId: "root", type: "task", taskId: "8" }]);
  const reference = { ...doc("memo", [{ id: "b", parentId: "root", type: "reference", taskId: "8" }]), id: referenceId };
  const state = { revision: "6", orgRevision: "4", taskMapDocuments: [original, reference] };
  const convert = (map, nodeId) => ({ ...map, revision: 4, document: { ...map.document,
    nodes: [map.document.nodes[0], { id: nodeId, parentId: "root", type: "text", text: "保留标题" }] } });
  const converted = convert(original, "a"), detached = convert(reference, "b");
  const receipt = { revision: "7", orgRevision: "4", mapId: id, nodeIds: ["a"], deletedTaskIds: ["8"],
    mapVersions: { [id]: 4, [referenceId]: 4 }, taskMapDocuments: [converted, detached] };
  const patch = personalConversionDocuments(state, receipt, "6");
  assert.deepEqual([...patch.deleted], ["8"]);
  assert.equal(patch.taskIds.size, 0);
  assert.equal(patch.documents[1].document.nodes[1].type, "text");
  assert.equal(personalConversionDocuments(state, { ...receipt, revision: "8" }, "6"), null);
  assert.equal(personalConversionDocuments(state, { ...receipt, orgRevision: "5" }, "6"), null);
  assert.equal(personalConversionDocuments(state, { ...receipt, replayed: true }, "6"), null);
  assert.equal(personalConversionDocuments(state, { ...receipt, taskMapDocuments: [converted] }, "6"), null);
  assert.equal(personalConversionDocuments(state, { ...receipt, mapVersions: { [id]: 4 } }, "6"), null);
});

test("document commands preserve source versions supplied through an explicit write context", () => {
  const source = "22222222-2222-4222-8222-222222222222";
  const workspace = { documentStorageVersion: 1, taskMapDocuments: [doc()], tasks: [], orgRevision: "4" };
  const request = mapCommandRequest("moveTaskNode", [mapPositionId(source, "a"), {},
    { documentStorageVersion: 1, mapVersions: { [source]: 8, [id]: 1 } }], workspace);
  assert.deepEqual(request.payload.context.mapVersions, { [source]: 8, [id]: 3 });
});

test("text response permissions come from the node even if the containing map is manageable", () => {
  const map = doc("tree", [{ id: "a", parentId: "root", type: "text", text: "受限路径" }]);
  map.nodeCapabilities.a.canEditText = false;
  const response = adaptMapResponse({ mapId: id, nodeIds: ["a"], taskMapDocuments: [map] }, "updateTask", []);
  assert.equal(response.item.canEditTask, false);
  assert.equal(response.item.canEdit, false);
});

test("acknowledged pastes advance clipboard source revisions without adopting unrelated maps", () => {
  const source = { sourceNodeId: mapPositionId(id, "a"), sourceNodeVersion: 2, sourceMapVersions: { [id]: 3 } };
  const clipboard = { ...source, sources: [source] };
  const next = advanceMapClipboard(clipboard, { mapVersions: { [id]: 4, unrelated: 10 } });
  assert.deepEqual(next.sourceMapVersions, { [id]: 4 });
  assert.deepEqual(next.sources[0].sourceMapVersions, { [id]: 4 });
  assert.deepEqual(clipboard.sourceMapVersions, { [id]: 3 }, "queued snapshots stay immutable");
});
