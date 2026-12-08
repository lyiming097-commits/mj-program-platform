import assert from 'node:assert/strict';
import test from 'node:test';
import { personalTaskMembership } from './taskPersonalTaskMembership.js';
import { taskBelongsToPersonalWork } from './taskTodoIncoming.js';
import { buildTaskTodoTimelineProjection } from './taskTodoTimelineProjection.js';
import { filterPersonalTaskTree } from './taskPersonalTaskFilters.js';
import { personalTaskUnfinishedCounts } from './taskPersonalTaskCounts.js';
import { todoTimelineDayPickerTree } from './taskTodoTimelineDayPicker.js';

const today = '2026-11-03';
const task = (id, creator, responsible, extra = {}) => ({ id, isTask: true, content: id,
  createdByUserId: creator, assigneeUserId: responsible, workflowStage: 'processing', ...extra });
const tasks = [task('mine', 'me', 'me'), task('empty', 'me', ''), task('sent', 'me', 'other'),
  task('received', 'other', 'me'), task('context', 'other', 'other', { startDate: '2030-01-01' }),
  task('unrelated', 'other', 'other')];
const version = { effectiveDate: '0001-01-01', sharedTree: true, version: 1,
  categories: [{ id: 'inbox', name: '他人交办我的', defaultRole: 'incoming' },
    { id: 'empty-label', name: '独立标签' }], taskCategories: [], taskPlacements: [
    { taskId: 'received', categoryId: 'inbox' }, { taskId: 'context', parentTaskId: 'received' },
    ...['mine', 'empty', 'sent', 'unrelated'].map((taskId) => ({ taskId, inDay: true }))] };
const options = { versions: [version], currentUserId: 'me', masterTree: true,
  calendarRange: { start: today, end: today }, includeIncoming: false };
const dayOf = (projection) => projection.years.flatMap((y) => y.months).flatMap((m) => m.weeks)
  .flatMap((w) => w.days).find((d) => d.date === today);
const children = (row) => [...(row.children || row.categories || []), ...(row.entries || [])];
const node = (row) => ({ ...(row.task || {}), id: row.id, taskId: row.task?.id,
  kind: row.task ? 'task' : 'category', children: children(row).map(node) });
const taskIds = (root) => [root.taskId, ...(root.children || []).flatMap(taskIds)].filter(Boolean).sort();

test('master union uses actual creator or responsible, not provenance, and excludes memo', () => {
  for (const row of tasks) {
    const expected = ['mine', 'empty', 'sent', 'received'].includes(row.id);
    assert.equal(personalTaskMembership(row, 'master', 'me'), expected);
    assert.equal(taskBelongsToPersonalWork(row, 'me'), expected);
  }
  assert.equal(personalTaskMembership({ ...tasks[0], sourceViewKey: 'memo' }, 'master', 'me'), false);
});
test('master keeps all related work, carried context and pure labels without source directories', () => {
  const day = dayOf(buildTaskTodoTimelineProjection(tasks, today, { ...options, fullTree: true, collectionMode: 'master' }));
  const root = { personalCollectionMode: 'master', personalCollectionOwner: 'me',
    children: [...day.categories, ...day.rootEntries].map(node) };
  const filtered = filterPersonalTaskTree(root, { today, status: 'all', horizon: 'all' });
  assert.deepEqual(taskIds(filtered), ['context', 'empty', 'mine', 'received', 'sent']);
  assert.ok(filtered.children.some((row) => row.id === 'empty-label'));
  assert.equal(day.categories.some((row) => row.incomingRoot), false);
  assert.equal(personalTaskUnfinishedCounts(tasks, today, options).master, 5);
});
test('date uses master relationships but still applies dates and outgoing exception before carry', () => {
  const day = dayOf(buildTaskTodoTimelineProjection(tasks.map((row) => ({ ...row, createdAt: '2026-11-01' })), today, options));
  assert.deepEqual([...day.visibleTaskIds].sort(), ['context', 'mine', 'received'],
    'unassigned creator work, like outgoing work, no longer actively appears after creation day');
  assert.equal(day.categories.find((row) => row.id === 'inbox').entries[0].id, 'received');
});
test('master navigator has independent selection, a plain root, and optional memo sibling', () => {
  const root = { children: [{ id: 'todo-timeline:root', title: '个人工作', children: [
    { id: 'todo-timeline:month-picker', children: [{ id: 'todo-timeline:week:2026-11:2026-W45',
      children: [{ id: 'day', timelineDate: today, title: '星期二', children: [] }] }] }] }] };
  const result = todoTimelineDayPickerTree(root, { monthKey: '2026-11', weekKey: '2026-W45',
    date: today, masterSelected: true });
  assert.equal(result.children[0].timelineMasterSelected, true);
  assert.equal(result.children[0].timelineAllSelected, false);
  assert.equal(result.children[0].children[0].title, '全部任务');
});
test('unrelated long reminders cannot seed lightweight calendar days or search dates', () => {
  const unrelated = task('other-long', 'other', 'other', { planningHorizon: 'long',
    createdAt: today, startDate: '2026-11-01', estimatedCompletionDate: '2026-11-10' });
  const projection = buildTaskTodoTimelineProjection([unrelated], today, { ...options,
    versions: [], activeMonth: '2026-12', calendarRange: undefined });
  const day = dayOf(projection);
  assert.equal(day.taskCount, 0);
  assert.equal(projection.entries.length, 0);
});

test('empty fallback labels disappear while ordinary empty labels remain', () => {
  const state = { ...version, taskPlacements: version.taskPlacements.map((row) =>
    row.taskId === 'received' ? { taskId: row.taskId, inDay: true } : row) };
  const day = dayOf(buildTaskTodoTimelineProjection(tasks, today,
    { ...options, versions: [state], fullTree: true, collectionMode: 'master' }));
  assert.equal(day.categories.some((row) => row.id === 'inbox'), false);
  assert.equal(day.categories.some((row) => row.id === 'empty-label'), true);
});

test('a foreign creator overrides stale personal-original markers', () => {
  const foreign = task('received', 'other', 'me', { personalWorkOwnerId: 'me', originalTodoCategoryId: 'ref' });
  const state = { ...version, categories: [{ id: 'ref', name: '旧本体标记', contentTaskId: 'received',
    displayType: 'task', isOriginal: true }], taskPlacements: [{ taskId: 'received', hidden: true }] };
  const projection = buildTaskTodoTimelineProjection([foreign], today,
    { ...options, versions: [state], fullTree: true, collectionMode: 'master' });
  const occurrence = projection.taskInstances.find((row) => row.timelineNodeId === 'ref');
  assert.equal(occurrence.isOriginal, false);
  assert.equal(occurrence.isReference, true);
});

test('adopted memo stays in collections with original identity but is absent from dates', () => {
  const original = task('memo', 'me', 'me', { sourceViewKey: 'memo', sourceUserId: 'me',
    originalTodoCategoryId: '21', startDate: today });
  const state = { ...version, categories: [{ id: '20', name: '备忘录', defaultRole: 'memo' },
    { id: '21', name: '任务', parentId: '20', contentTaskId: 'memo', displayType: 'task', isOriginal: true },
    { id: '22', name: '明确引用', parentId: '20', contentTaskId: 'memo', displayType: 'task', isOriginal: false }],
    taskPlacements: [{ taskId: 'memo', hidden: true }] };
  assert.equal(personalTaskMembership(original, 'master', 'me'), true);
  assert.equal(personalTaskMembership({ ...original, assigneeUserId: 'other' }, 'incoming', 'other'), true);
  const projection = buildTaskTodoTimelineProjection([original], today, { ...options, versions: [state],
    fullTree: true, collectionMode: 'master' });
  const day = dayOf(projection);
  assert.equal(day.categories[0].defaultRole, 'memo');
  assert.deepEqual(day.categories[0].children.map(row => row.taskEntry.isOriginal), [true, false]);
  const dateProjection = dayOf(buildTaskTodoTimelineProjection([original], today, { ...options, versions: [state] }));
  assert.deepEqual(dateProjection.visibleTaskIds, []);
  assert.deepEqual(dateProjection.categories, []);
});

test('dates exclude the fixed memo subtree by occurrence and recalculate after moving a branch out', () => {
  const rows = [task('a', 'me', 'me', { personalWorkOwnerId: 'me', startDate: '2026-11-01',
    estimatedCompletionDate: '2026-11-06', originalTodoCategoryId: 'original' }),
    task('b', 'other', 'me'), task('c', 'me', 'me'), task('outside', 'me', 'me')];
  const state = { ...version, categories: [
    { id: 'memo', name: '改过显示名', defaultRole: 'memo', startDate: today },
    { id: 'inbox', name: '他人交办我的', defaultRole: 'incoming', parentId: 'memo' },
    { id: 'original', name: '本体', parentId: 'inbox', contentTaskId: 'a', displayType: 'task', isOriginal: true },
    { id: 'note', name: '当日备注', parentTaskId: 'b', startDate: today },
    { id: 'outside-reference', name: '外部引用', contentTaskId: 'a', displayType: 'task', isOriginal: false },
    { id: 'ordinary', name: '备忘录', startDate: today },
  ], taskPlacements: [{ taskId: 'a', hidden: true }, { taskId: 'b', categoryId: 'original' },
    { taskId: 'c', parentTaskId: 'b' }, { taskId: 'outside', categoryId: 'ordinary' }] };
  const config = { ...options, versions: [state], calendarRange: { start: '2026-11-01', end: '2026-11-08' } };
  const before = JSON.stringify(state);
  const projection = buildTaskTodoTimelineProjection(rows, today, config);
  for (const day of projection.years.flatMap(y => y.months).flatMap(m => m.weeks).flatMap(w => w.days)) {
    assert.equal(day.categories.some(row => row.id === 'memo'), false);
    assert.equal(day.visibleTaskIds.includes('b'), false);
    assert.equal(day.visibleTaskIds.includes('c'), false);
    assert.equal(day.entries.some(row => ['b', 'c'].includes(row.id)), false);
    assert.equal(day.taskCount, day.date === today ? 2 : day.date <= '2026-11-06' ? 1 : 0, day.date);
  }
  const day = dayOf(projection);
  assert.equal(day.categories.some(row => row.id === 'ordinary'), true, 'ordinary names are not reserved');
  const reference = projection.taskInstances.find(row => row.timelineNodeId === 'outside-reference');
  assert.equal(reference.isReference, true);
  assert.equal(reference.timelineLocationCount, 1, 'hidden memo occurrences do not count as date locations');
  assert.deepEqual(dayOf(buildTaskTodoTimelineProjection(rows, today,
    { ...config, fullTree: true, collectionMode: 'master' })).visibleTaskIds.sort(), ['a', 'b', 'c', 'outside']);
  const moved = { ...state, categories: state.categories.map(row => row.id === 'inbox' ? { ...row, parentId: '' } : row) };
  assert.deepEqual(dayOf(buildTaskTodoTimelineProjection(rows, today,
    { ...config, versions: [moved] })).visibleTaskIds.sort(), ['a', 'b', 'c', 'outside']);
  assert.equal(JSON.stringify(state), before, 'date filtering never edits the shared tree');
});

test('a preserved explicit memo reference remains in master but does not seed identity collections', () => {
  const root = { personalCollectionMode: 'master', personalCollectionOwner: 'me', children: [
    { ...task('memo-ref', 'other', 'other'), kind: 'task', taskId: 'memo-ref',
      timelineLegacyMemoNodeId: '100', children: [] }] };
  assert.equal(filterPersonalTaskTree(root, { status: 'all', horizon: 'all', today }).children.length, 1);
  assert.equal(filterPersonalTaskTree(root, { status: 'all', horizon: 'all', today, mode: 'all' }).children.length, 0);
  const counts = personalTaskUnfinishedCounts([root.children[0]], today, { ...options, versions: [{ ...version,
    categories: [{ id: 'memo-ref', name: '引用', contentTaskId: 'memo-ref', displayType: 'task', legacyMemoNodeId: '100' }],
    taskPlacements: [{ taskId: 'memo-ref', hidden: true }] }] });
  assert.equal(counts.master, 1);
  assert.equal(counts.all, 0);
});

test('external-created fallback is filtered, carried, and pruned just like incoming', () => {
  const external = task('external', 'me', 'me', { sourceScope: 'company', startDate: '2030-01-01' });
  const state = { ...version, categories: [
    { id: 'fallback', name: '其他视图（我创建的）', defaultRole: 'external-created' },
    { id: 'ordinary', name: '其他视图（我创建的）' }], taskPlacements: [{ taskId: 'external', categoryId: 'fallback' }] };
  const config = { ...options, versions: [state] };
  const hidden = dayOf(buildTaskTodoTimelineProjection([external], today, config));
  assert.equal(hidden.categories.some((row) => row.id === 'fallback'), false);
  const full = buildTaskTodoTimelineProjection([external], today, { ...config, fullTree: true, collectionMode: 'master' });
  const day = dayOf(full);
  assert.equal(day.categories.find((row) => row.id === 'fallback').entries[0].isReference, true);
  assert.equal(day.categories.some((row) => row.id === 'ordinary'), true);
  const removed = dayOf(buildTaskTodoTimelineProjection([external], today,
    { ...config, versions: [{ ...state, taskPlacements: [{ taskId: 'external', hidden: true }] }], fullTree: true, collectionMode: 'master' }));
  assert.equal(removed.categories.some((row) => row.id === 'fallback'), false);
  assert.equal(removed.categories.some((row) => row.id === 'ordinary'), true);
});
