import assert from "node:assert/strict";
import test from "node:test";
import { createTaskSourceResolver, formatTaskSource, taskNodeSourceLabel, taskSourceTaskId, taskSourceDestination, personalTaskSourcePosition } from "./taskSource.js";

test("source footers show the same provenance on originals, references and summaries", () => {
  const resolve = createTaskSourceResolver({ userId: "me" });
  const task = { id: "1", isOriginal: true, sourceScope: "company" };
  const node = { kind: "task", task, isOriginal: true, isReference: false };
  assert.equal(taskNodeSourceLabel(node, resolve), "公司任务");
  assert.equal(taskNodeSourceLabel({ ...node, isOriginal: false, isReference: true }, resolve), "公司任务");
  assert.equal(taskNodeSourceLabel({ ...node, isOriginal: false, personalSummary: true }, resolve), "公司任务");
  assert.equal(taskNodeSourceLabel({ ...node, isReference: true }, resolve), "公司任务");
  assert.equal(taskNodeSourceLabel({ kind: "task", isReference: true, sourceScope: "person", createdByUserId: "me" }, resolve), "工作计划");
  assert.equal(taskNodeSourceLabel({ kind: "task", isReference: true }, resolve), "来源未知");
  assert.equal(taskNodeSourceLabel({ ...node, isReference: true, detailsRedacted: true }, resolve), "");
  assert.equal(taskNodeSourceLabel({ ...node, isReference: true, quickCreate: true }, resolve), "");
  assert.equal(taskNodeSourceLabel({ ...node, isReference: true, kind: "category" }, resolve), "");
});

test("creation source survives moves and references across views", () => {
  const source = createTaskSourceResolver({ userId: "me", departments: [{ id: "2", name: "产品部" }],
    views: [{ viewId: "8", key: "custom", name: "项目" }] });
  assert.equal(source({ sourceScope: "company", treeScope: "person", isReference: true }), "公司任务");
  assert.equal(source({ sourceScope: "department", sourceDepartmentId: "2", originScope: "company" }), "产品部");
  assert.equal(source({ sourceViewId: "8", sourceViewKey: "custom", createdByUserId: "me" }), "我的-项目");
  assert.equal(source({ sourceScope: "person", createdByUserId: "me" }), "工作计划");
  assert.equal(source({ sourceScope: "person", createdByUserId: "other", createdByName: "同事" }), "同事");
});

test("archive sources follow current task provenance and never fall back to old snapshots", () => {
  const source = createTaskSourceResolver({ userId: "me", views: [{ viewId: "8", name: "后来改名" }] });
  assert.equal(source({ manualArchive: true, source: { key: "view:8", name: "归档时的视图" } }), "我的-归档时的视图");
  assert.equal(source({ manualArchive: true, source: { key: "person:me", name: "自己创建" } }), "工作计划");
  assert.equal(source({ manualArchive: true, sourceScope: "company", archiveRecord: {
    snapshot: { source: { key: "view:8", name: "旧来源" } } } }), "公司任务");
  assert.equal(formatTaskSource({ key: "person:other", name: "同事" }, "me"), "同事");
});

test("missing and protected sources are never inferred from current placement or another department", () => {
  const source = createTaskSourceResolver({ userId: "me" });
  assert.equal(source({ sourceScope: "company", detailsRedacted: true }), "");
  assert.equal(source({ sourceScope: "company", canViewDetails: false }), "");
  assert.equal(source({ canViewDetails: false, task: { sourceScope: "company" } }), "");
  assert.equal(source({ treeScope: "company" }), "来源未知");
  assert.equal(source({ sourceScope: "department", sourceDepartmentId: "2", originDepartmentId: "3", originDepartmentName: "研发部" }), "部门任务");
  assert.equal(source({ sourceViewId: "8", sourceViewKey: "custom" }), "自定义视图");
});

test("source destinations use creation ownership, not the current reference or snapshot ID", () => {
  assert.equal(taskSourceTaskId({ taskId: "42", id: "task:reference" }), "42");
  assert.equal(taskSourceTaskId({ manualArchive: true, taskId: "archive:2", archiveRecord: { taskId: "42" } }), "42");
  assert.equal(taskSourceTaskId({ detailsRedacted: true, taskId: "42" }), "");
  assert.equal(taskSourceDestination({ sourceScope: "company", treeScope: "person" }).targetView, "company");
  assert.equal(taskSourceDestination({ sourceScope: "department", sourceDepartmentId: "7", treeDepartmentId: "8" }).treeDepartmentId, "7");
  assert.equal(taskSourceDestination({ sourceScope: "person", sourceUserId: "other", createdByUserId: "me" }).treeUserId, "other");
  assert.equal(taskSourceDestination({ sourceViewId: "9", sourceViewKey: "custom" },
    [{ id: "custom:9", viewId: "9", ownerUserId: "owner" }]).targetProjectionKey, "custom:9:owner");
  assert.throws(() => taskSourceDestination({ sourceViewId: "9", sourceViewKey: "custom" }), /无权/);
});

test("personal source navigation follows saved originals across rollover, not task date filters", () => {
  const task = { id: "1", sourceUserId: "me", personalWorkOwnerId: "me", createdByUserId: "me", startDate: "2020-01-01" };
  const day = (date, version, isOriginal, hidden = false) => ({ effectiveDate: date, version, dailyArrangement: true,
    taskPlacements: [{ taskId: "1", isOriginal, hidden }] });
  const workspace = { treeUserId: "me", todoTimelineVersions: [day("2026-11-12", 1, true), day("2026-11-12", 2, true, true),
    day("2026-11-13", 1, true), day("2026-11-14", 1, false)] };
  assert.equal(personalTaskSourcePosition(workspace, task, "2026-11-13").timelineDate, "2026-11-13");
  workspace.todoTimelineVersions[2].taskPlacements = [];
  assert.equal(personalTaskSourcePosition(workspace, task, "2026-11-13"), null);
  workspace.personalCollectionVersions = [{ effectiveDate: "0001-01-01", version: 1,
    categories: [{ id: "memo", defaultRole: "memo" }, { id: "folder", parentId: "memo" }],
    taskPlacements: [{ taskId: "1", categoryId: "folder" }] }];
  assert.equal(personalTaskSourcePosition(workspace, task, "2026-11-13").memo, true);
});
