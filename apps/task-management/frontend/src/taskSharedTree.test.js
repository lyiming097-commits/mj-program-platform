import assert from 'node:assert/strict';
import test from 'node:test';
import { buildTaskTodoTimelineProjection, todoTimelineStateForDate, applyTodoTimelineMutation } from './taskTodoTimelineProjection.js';

const today = '2026-10-20';
const task = (id, extra = {}) => ({ id, content: id, isTask: true, personalWorkOwnerId: 'me',
  workflowStage: 'processing', startDate: today, ...extra });
const shared = (categories = [], taskPlacements = []) => ({ effectiveDate: '0001-01-01', sharedTree: true,
  version: 1, categories, taskPlacements, taskCategories: [] });
function project(tasks, version, extra = {}) {
  return buildTaskTodoTimelineProjection(tasks, today, {
    versions: [version], currentUserId: 'me', activeMonth: '2026-10', ...extra,
  });
}
const day = (projection, date = today) => projection.years.flatMap(y => y.months).flatMap(m => m.weeks)
  .flatMap(w => w.days).find(d => d.date === date);
function flatten(day) {
  const result = [];
  const visit = (row) => {
    const id = row.taskEntry ? row.taskEntry.id : row.id;
    if (id) result.push(id);
    [...(row.children || row.categories || []), ...(row.entries || [])].forEach(visit);
  };
  [...day.categories, ...day.rootEntries].forEach(visit);
  return result;
}

test('shared tree carries all descendants including future and completed work, plus ancestors only', () => {
  const tasks = [task('parent', { startDate: '2026-10-30' }), task('active'),
    task('future', { startDate: '2026-11-01' }), task('done', { workflowStage: 'completed', startDate: '2026-10-01', timelineEndDate: '2026-10-01' }),
    task('sibling', { startDate: '2026-10-30' })];
  const v = shared([{ id: '10', name: '叶标签', parentTaskId: 'future' }, { id: '11', name: '无关标签' }], [
    { taskId: 'parent', inDay: true }, { taskId: 'active', parentTaskId: 'parent' },
    { taskId: 'future', parentTaskId: 'active' }, { taskId: 'done', parentTaskId: 'active' },
    { taskId: 'sibling', parentTaskId: 'parent' },
  ]);
  const result = day(project(tasks, v));
  assert.deepEqual(new Set(result.visibleTaskIds), new Set(['parent', 'active', 'future', 'done']));
  assert.ok(flatten(result).includes('10'));
  assert.ok(!flatten(result).includes('11'));
  assert.equal(flatten(result).filter(id => id === 'parent').length, 1);
});

test('a short active task carries a long descendant even before its reminder date', () => {
  const v = shared([], [
    { taskId: 'short', inDay: true }, { taskId: 'long', parentTaskId: 'short' },
  ]);
  const p = project([
    task('short'),
    task('long', { planningHorizon: 'long', startDate: '2026-10-01',
      estimatedCompletionDate: '2026-11-01', createdAt: '2026-10-01T00:00:00+08:00',
      planningHorizonChangedAt: '2026-10-01T00:00:00+08:00' }),
  ], v);
  assert.deepEqual(new Set(day(p).visibleTaskIds), new Set(['short', 'long']));
});

test('my tasks includes standalone labels, undated completed work and all future work', () => {
  const v = shared([{ id: '10', name: '独立标签' }]);
  const tasks = [task('future', { startDate: '2027-01-01' }),
    task('done', { startDate: null, workflowStage: 'completed' })];
  assert.equal(day(project(tasks, v)).taskCount, 0);
  assert.ok(!flatten(day(project(tasks, v))).includes('10'));
  const all = day(project(tasks, v, { fullTree: true }));
  assert.equal(all.taskCount, 2);
  assert.ok(flatten(all).includes('10'));
});

test('plan, unfinished today and terminal date are a union, never daily copies', () => {
  const v = shared();
  const planned = task('a', { startDate: '2026-10-14', estimatedCompletionDate: '2026-10-16' });
  for (const workflowStage of ['completed', 'terminated']) {
    const p = project([{ ...planned, workflowStage, timelineEndDate: '2026-10-18' }], v);
    assert.deepEqual([14, 15, 16, 17, 18, 19, 20].filter(d => day(p, `2026-10-${d}`).taskCount), [14, 15, 16, 18]);
  }
  const p = project([task('none', { startDate: null }), task('estimate', { startDate: null, estimatedCompletionDate: '2026-10-30' }),
    task('future', { startDate: '2026-10-30' })], v);
  assert.deepEqual(new Set(day(p).visibleTaskIds), new Set(['none', 'estimate']));
});

test('one mutation updates yesterday and tomorrow with the same identities and original flags', () => {
  const before = shared([], [{ taskId: 'a', inDay: true }]);
  const after = { ...shared([{ id: '10', name: '统一父级' }], [{ taskId: 'a', categoryId: '10' }]), version: 2 };
  const updated = applyTodoTimelineMutation({ versions: [before] }, { timelineVersion: after }, today);
  for (const date of ['2026-10-19', '2026-10-20', '2026-10-21']) {
    assert.equal(todoTimelineStateForDate({ versions: updated.todoTimelineVersions }, date), updated.todoTimelineVersions[0]);
  }
  const p = project([task('a', { startDate: '2026-10-19', estimatedCompletionDate: '2026-10-21' })], after);
  for (const date of ['2026-10-19', '2026-10-20', '2026-10-21']) {
    assert.ok(flatten(day(p, date)).includes('10'));
    const entry = p.taskInstances.find(e => e.id === 'a' && e.effectiveDate === date);
    assert.equal(entry.isOriginal, true);
    assert.equal(entry.isReference, false);
  }
});

test('explicit references keep separate positions without creating duplicate originals', () => {
  const v = shared([
    { id: '10', name: 'A', contentTaskId: 'a', displayType: 'task', isOriginal: true },
    { id: '11', name: 'A', contentTaskId: 'a', displayType: 'task', isOriginal: false },
  ], [{ taskId: 'a', hidden: true }]);
  const p = project([task('a', { originalTodoCategoryId: '10' })], v);
  const shown = p.taskInstances.filter(e => e.effectiveDate === today && e.timelineNodeId);
  assert.equal(shown.length, 2);
  assert.equal(shown.filter(e => e.isOriginal).length, 1);
  assert.equal(shown.filter(e => e.isReference).length, 1);
});

test('a new label is active only on its own date and keeps ancestors without activating descendants', () => {
  const v = shared([
    { id: 'parent-label', name: '父标签' },
    { id: 'new-label', name: '当天新建', startDate: today, parentId: 'parent-label' },
    { id: 'sibling', name: '无关同级', parentId: 'parent-label' },
    { id: 'child-label', name: '别日下级', startDate: '2026-10-22', parentId: 'new-label' },
  ], [{ taskId: 'future', categoryId: 'new-label' }]);
  const p = project([task('future', { startDate: '2026-10-30' })], v);
  assert.deepEqual(new Set(flatten(day(p))), new Set(['parent-label', 'new-label']));
  assert.equal(day(p).taskCount, 0);
  assert.deepEqual(flatten(day(p, '2026-10-21')), []);
  assert.deepEqual(new Set(flatten(day(p, '2026-10-22'))), new Set(['parent-label', 'new-label', 'child-label']));
  const carried = flatten(day(p, '2026-10-30'));
  assert.ok(carried.includes('new-label'));
  assert.ok(!carried.includes('child-label'));
  assert.ok(!carried.includes('sibling'));
  assert.ok(flatten(day(project([task('future', { startDate: '2026-10-30' })], v, { fullTree: true }))).includes('sibling'));
});

test('label conversion drops its old active date and follows the new task dates', () => {
  const v = shared([{ id: 'position', name: '周一标签', startDate: '2026-10-19' }]);
  assert.ok(flatten(day(project([], v), '2026-10-19')).includes('position'));
  const next = shared([{ id: 'position', name: '周一标签', contentTaskId: 'new-task', displayType: 'task', isOriginal: true }],
    [{ taskId: 'new-task', hidden: true }]);
  const p = project([task('new-task', { startDate: '2026-10-21' })], next);
  assert.deepEqual(flatten(day(p, '2026-10-19')), []);
  assert.deepEqual(flatten(day(p)), []);
  assert.ok(flatten(day(p, '2026-10-21')).includes('new-task'));
});
