import assert from "node:assert/strict";
import test from "node:test";
import { findMindMapSearchResults } from "./taskMindMapSearch.js";
import { ARCHIVE_PENDING_ID, ARCHIVE_TRASH_ID, archiveDrop, archiveLabelOptions, buildManualArchiveTree, previewArchiveChange } from "./taskManualArchive.js";

const archive = () => ({ version: 3, labels: [
  { id: "second", title: "同名", parentId: null, sortOrder: 1 },
  { id: "child", title: "下级", parentId: "first", sortOrder: 0 },
  { id: "first", title: "同名", parentId: null, sortOrder: 0 },
], records: [{ id: "capture-1", labelId: "child", taskId: "42", status: "available", task: {
  id: "42", content: "归档时的标题", workflowState: "completed", timelineEndDate: "2026-11-12",
  assignees: [{ userId: "me", userName: "负责人" }], detailText: "归档时的详情",
} }] });

test("label paths use parent identities and sibling order, preserving equal names and their saved input", () => {
  const data = archive(), before = structuredClone(data);
  const options = archiveLabelOptions(data.labels);
  assert.deepEqual(options.map(row => [row.id, row.path, row.depth]), [
    ["first", "同名", 0], ["child", "同名 / 下级", 1], ["second", "同名", 0],
  ]);
  const tree = buildManualArchiveTree(data);
  assert.equal(tree.children.length, 4);
  assert.deepEqual(tree.children.slice(0, 2).map(row => row.title), ['待归档', '回收站']);
  assert.equal(tree.children[2].children[0].archiveLabelId, "child");
  assert.deepEqual(data, before);
});

test("archive references keep separate position IDs but share their real task identity", () => {
  const data = archive();
  data.records.push({ ...structuredClone(data.records[0]), id: "capture-2" });
  const tree = buildManualArchiveTree(data);
  const records = tree.children[2].children[0].children;
  assert.equal(tree.summaryCount, 2);
  assert.notEqual(records[0].id, records[1].id);
  assert.equal(records[0].taskId, records[1].taskId);
  for (const node of records) {
    assert.equal(node.taskId, "42");
    assert.equal(node.archiveRecord.taskId, "42");
    assert.equal(node.title, "归档时的标题");
    assert.equal(node.workflowState, "completed");
    assert.equal(node.timelineEndDate, "2026-11-12");
    assert.equal(node.isOriginal, false);
    assert.equal(node.isReference, true);
    assert.equal(node.canEditTask, false);
    assert.equal(node.canDeleteTask, false);
    assert.equal(node.canMoveNode, true);
    assert.equal(node.canProcessTask, false);
    assert.deepEqual(node.availableProcessActions, []);
  }
});

test("supervised archives preserve records while disabling label management and creation", () => {
  const data = archive(), tree = buildManualArchiveTree(data, { readOnly: true });
  assert.equal(tree.canCreateCategory, false);
  const labels = [...tree.children, tree.children[2].children[0]];
  assert.ok(labels.every(node => node.canManage === false && node.canInlineRename === false && node.canCreateCategory === false));
  assert.equal(tree.children[2].children[0].children[0].archiveRecord.task.detailText, "归档时的详情");
});

test("invalid references retain removable placeholders without exposing legacy snapshots", () => {
  for (const status of ["deleted", "unavailable", "not-task"]) {
    const data = archive();
    Object.assign(data.records[0], { status, task: null, snapshot: { content: "旧隐私内容" } });
    const node = buildManualArchiveTree(data).children[2].children[0].children[0];
    assert.equal(node.archiveUnavailable, true);
    assert.equal(node.kind, "category");
    assert.equal(node.canViewDetails, false);
    assert.notEqual(node.title, "旧隐私内容");
    assert.equal(node.archiveRecordId, "capture-1");
  }
});

test('archive moves, recycling and recovery preserve identities and protect fixed folders', () => {
  const data = archive();
  const tree = buildManualArchiveTree(data);
  const record = tree.children[2].children[0].children[0];
  const pending = tree.children[0];
  const command = archiveDrop([record], pending);
  assert.equal(command.target.id, ARCHIVE_PENDING_ID);
  previewArchiveChange(data, command);
  assert.equal(data.records[0].labelId, ARCHIVE_PENDING_ID);
  assert.ok(archiveDrop([pending], tree.children[3]).error);
  assert.ok(archiveDrop([record], tree).error);
  previewArchiveChange(data, { action: 'remove-record', recordId: record.archiveRecordId });
  assert.equal(data.records[0].labelId, ARCHIVE_TRASH_ID);
  assert.equal(buildManualArchiveTree(data).summaryCount, 0);
  previewArchiveChange(data, { action: 'restore-record', recordId: record.archiveRecordId });
  assert.equal(data.records[0].labelId, ARCHIVE_PENDING_ID);
  assert.equal(data.records[0].task.content, '归档时的标题');
  assert.equal(data.records[0].task.title, undefined);
  assert.equal(data.records[0].taskId, '42');
});

test('trash month projection preserves a category across years and restores the original hierarchy', () => {
  const data = archive();
  data.records.push({ ...structuredClone(data.records[0]), id: 'capture-2', task: {
    ...data.records[0].task, endedAt: '2026-12-31T16:01:00Z', timelineEndDate: '2026-12-31',
  } }, { ...structuredClone(data.records[0]), id: 'capture-3', task: { content: '旧成果' } });
  previewArchiveChange(data, { action: 'remove-label', labelId: 'first' });
  const before = structuredClone(data);
  const tree = buildManualArchiveTree(data);
  const trash = tree.children.find(row => row.archiveLabelId === ARCHIVE_TRASH_ID);
  const category = trash.children.find(row => row.archiveLabelId === 'first');
  const child = category.children[0];
  assert.deepEqual(child.children.map(row => row.title), ['2027年1月', '2026年11月', '日期未记录']);
  assert.equal(child.summaryCount, 3);
  assert.equal(tree.summaryCount, 0);
  assert.deepEqual(data, before, 'projection never rewrites archive structure');
  assert.ok(archiveDrop([child.children[0].children[0]], child.children[1]).error);
  assert.ok(archiveDrop([child.children[0]], tree.children[0]).error);
  previewArchiveChange(data, { action: 'restore-label', labelId: 'first' });
  assert.equal(data.labels.find(row => row.id === 'first').parentId, null);
  assert.equal(data.labels.find(row => row.id === 'child').parentId, 'first');
  assert.ok(data.records.every(row => row.labelId === 'child'));
});

test('archive search uses immutable title, classification and completion date even when the live task changes', () => {
  const tree = buildManualArchiveTree(archive());
  const live = new Map([['42', { id: '42', content: '原任务后来改名', canViewDetails: true }]]);
  assert.equal(findMindMapSearchResults(tree, '归档时的标题 2026-11', live).length, 1);
  assert.equal(findMindMapSearchResults(tree, '归档时的标题 下级', live).length, 1);
  assert.equal(findMindMapSearchResults(tree, '原任务后来改名', live).length, 0);
});

test('unavailable archive records do not disclose a stale completion month', () => {
  const data = archive(); data.records[0].labelId = ARCHIVE_TRASH_ID; data.records[0].status = 'unavailable';
  const trash = buildManualArchiveTree(data).children.find(node => node.archiveSystemRole === 'trash');
  assert.equal(trash.children[0].title, '日期未记录');
  assert.equal(trash.children[0].children[0].archiveSearchText, '');
});
