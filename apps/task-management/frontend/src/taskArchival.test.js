import assert from 'node:assert/strict';
import test from 'node:test';
import { isTaskArchived, taskWorkflowDisplayState, taskWorkflowDisplayLabel, taskWorkflowCardMeta,
  normalizeTaskProcessRecord, taskWorkflowActionColor, taskAllowedProcessActions } from './taskWorkflow.js';
import { taskCardPrimaryActions, taskCardDrawerActions } from './taskNodePresentation.js';
import { normalizeMindMapWorkflowFilterStates, loadTaskMindMapPreferences, saveTaskMindMapPreferences } from './taskMindMapPreferences.js';
import { filterTaskTreeByWorkflowStages } from './taskTreeWorkflowFilter.js';
import { personalBoardStages, personalBoardTasks } from './taskPersonalBoard.js';

const today = '2026-11-30';
const terminal = (stage, isArchived = false) => ({ id: stage, taskId: stage, kind: 'task', isTask: true,
  workflowStage: stage, workflowState: stage, isArchived, canViewDetails: true, acceptanceState: 'accepted',
  availableProcessActions: ['restarted', isArchived ? 'task_unarchived' : 'task_archived', 'progress'],
  timelineEndDate: '2026-11-27', children: [] });

test('global archive changes labels without changing terminal visuals or dates', () => {
  for (const stage of ['completed', 'terminated']) {
    const before = terminal(stage), archived = terminal(stage, true);
    assert.equal(isTaskArchived(archived), true);
    assert.equal(archived.workflowStage, stage);
    assert.equal(archived.workflowState, stage);
    assert.equal(taskWorkflowDisplayState(archived, today), 'archived');
    assert.equal(taskWorkflowDisplayLabel(archived, today), '归档');
    assert.deepEqual(taskWorkflowCardMeta(archived, today), { ...taskWorkflowCardMeta(before, today), value: 'archived', label: '归档' });
    assert.deepEqual(taskCardPrimaryActions(archived).map(row => row.action), ['restarted', 'task_unarchived']);
    assert.deepEqual(taskCardDrawerActions(archived), []);
    assert.deepEqual(taskCardPrimaryActions(before).map(row => row.action), ['restarted', 'task_archived']);
  }
  assert.equal(taskWorkflowActionColor('task_archived'), 'extension');
  assert.equal(taskWorkflowActionColor('task_unarchived'), 'extension');
});

test('archived cards are excluded from terminal columns, deduplicated in lists and retain necessary child paths', () => {
  const done = terminal('completed', true), stopped = terminal('terminated', true);
  const processing = { id: 'active', taskId: 'active', kind: 'task', workflowStage: 'processing', startDate: today, children: [] };
  const root = { id: 'root', children: [done, { ...done, id: 'reference', isReference: true }, stopped] };
  const stages = personalBoardStages(personalBoardTasks(root), today);
  assert.equal(stages.find(row => row.value === 'completed').tasks.length, 0);
  assert.equal(stages.find(row => row.value === 'terminated').tasks.length, 0);
  assert.equal(stages.find(row => row.value === 'archived').tasks.length, 2);
  assert.equal(filterTaskTreeByWorkflowStages(root, ['completed', 'terminated'], today).children.length, 0);
  assert.equal(filterTaskTreeByWorkflowStages(root, ['archived'], today).children.length, 3);
  const requiredPath = filterTaskTreeByWorkflowStages({ ...done, children: [processing] }, ['processing'], today);
  assert.equal(requiredPath.workflowFilterContext, true);
  assert.deepEqual(requiredPath.children, [processing]);
  assert.equal(done.isArchived, true);
});

test('archive actions never grant new powers and stale active/archive commands are removed', () => {
  assert.deepEqual(taskAllowedProcessActions({ ...terminal('processing'), isArchived: true,
    availableProcessActions: ['progress', 'task_archived', 'task_unarchived'] }), ['progress']);
  assert.equal(isTaskArchived({ ...terminal('processing'), isArchived: true }), false);
  assert.deepEqual(taskCardPrimaryActions({ ...terminal('completed'), availableProcessActions: [] }), []);
  assert.deepEqual(taskCardPrimaryActions({ ...terminal('completed'), availableProcessActions: ['restarted'] }), [{ action: 'restarted', label: '重启' }]);
  assert.deepEqual(taskCardPrimaryActions({ ...terminal('completed'), personalWorkReadOnly: true }), []);
});

test('archive history remains distinct from the legacy confirmation action', () => {
  const record = normalizeTaskProcessRecord({ action: 'task_archived', fromState: 'terminated', toState: 'archived' });
  assert.equal(record.fromState, 'terminated');
  assert.equal(record.toState, 'archived');
  assert.equal(record.toStateLabel, '已归档');
  assert.equal(normalizeTaskProcessRecord({ action: 'archived', fromState: 'pending_confirmation', toState: 'completed' }).toState, 'completed');
});

test('new and legacy accounts start with archive unchecked; an explicit choice persists independently', t => {
  const previous = globalThis.window, entries = new Map();
  globalThis.window = { localStorage: { getItem: key => entries.get(key) ?? null,
    setItem: (key, value) => entries.set(key, value), removeItem: key => entries.delete(key) } };
  t.after(() => { if (previous === undefined) delete globalThis.window; else globalThis.window = previous; });
  assert.equal(normalizeMindMapWorkflowFilterStates().includes('archived'), false);
  for (const version of [1, 4, 6, 7]) {
    entries.set('mj-program-platform:page-state:v1:task-management:mind-map:legacy', JSON.stringify({
      schemaVersion: version, workflowFilterStates: ['processing', 'completed', 'terminated', 'archived'],
    }));
    assert.equal(loadTaskMindMapPreferences('legacy').workflowFilterStates.includes('archived'), false);
  }
  saveTaskMindMapPreferences('alice', { workflowFilterStates: ['archived'] });
  saveTaskMindMapPreferences('bob', { workflowFilterStates: ['completed'] });
  assert.deepEqual(loadTaskMindMapPreferences('alice').workflowFilterStates, ['archived']);
  assert.deepEqual(loadTaskMindMapPreferences('bob').workflowFilterStates, ['completed']);
});
