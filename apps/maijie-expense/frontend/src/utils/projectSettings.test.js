import assert from 'node:assert/strict';
import { test } from 'node:test';
import { projectBearers, projectBearerNames, selectEngineeringProject } from './projectSettings.js';
import { accountingBearersLabel, selectExpenseOwnership } from './accountingDepartment.js';

test('project selection carries all configured bearers and old single-person settings still work', () => {
  const legacy = { id: 'p1', name: '工程甲', bearerId: 'one', bearerName: '承担人甲' };
  const source = { expenseAttribution: 'project', accountingDepartment: { id: 'old' } };
  const selected = selectEngineeringProject(source, legacy);
  assert.equal(accountingBearersLabel(selected), '承担人甲');
  const project = { id: 'p2', name: '工程乙', bearers: [{ id: 'one', name: '承担人甲' }, { id: 'two', name: '承担人乙' }] };
  const next = selectEngineeringProject(selected, project);
  assert.equal(accountingBearersLabel(next), '承担人甲、承担人乙');
  assert.equal(next.accountingDepartment, null);
  assert.equal(projectBearerNames(project), '承担人甲、承担人乙');
  next.projectBearers[0].name = '本地修改';
  assert.equal(projectBearers(project)[0].name, '承担人甲');
  assert.equal(accountingBearersLabel(selectEngineeringProject(next, null)), '—');
  selectExpenseOwnership(next, 'department');
  assert.deepEqual(next.projectBearers, []);
  assert.equal(accountingBearersLabel(next), '未选择');
});
