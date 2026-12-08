import assert from 'node:assert/strict';
import { test } from 'node:test';
import { readFile } from 'node:fs/promises';
import { subjectOptionsFor, subjectDefaultsFor, seedInformationCatalog, previewExpenseCategoryGroups, previewCategorySubjectLinks, categorySubjectLinkNeedsBackend, categoryLinkChanges, mergeSavedCategoryLinks, addSubjectCategory, missingSubjectCategories, categoryCatalogChanged } from './informationCatalogs.js';
import { categoryGroupsFor, effectiveExpenseCategories, CATALOG_CATEGORY_DEFINITIONS } from './expenseCategories.js';
import accountingCatalog from '../data/expenseAccountingSubjects.json' with { type: 'json' };

test('managed directories control custom grouping and disabled defaults without losing historical labels', () => {
  const directory = { expenseAccountingSubjectOptions: [{ value: '新增科目', label: '新增科目', category: '新增分组' }], expenseAccountingSubjectDefaults: { 飞机: '已停用科目' } };
  const options = subjectOptionsFor(directory);
  assert.deepEqual(options, directory.expenseAccountingSubjectOptions);
  assert.deepEqual(subjectDefaultsFor(directory, {}, options), {});
  assert.deepEqual(categoryGroupsFor(['火车', '自定义费用'], [{ name: '火车', group: '调整分组' }, { name: '自定义费用', group: '调整分组' }]),
    [{ label: '调整分组', values: ['火车', '自定义费用'] }]);
  assert.deepEqual(subjectOptionsFor({ expenseAccountingSubjectOptions: [] }), []);
  assert.deepEqual(seedInformationCatalog('expense-categories', []), { groups: [], items: [] });
});

test('all 82 second-level expenses link to an existing subject within the same first-level group', async () => {
  const backend = JSON.parse(await readFile(new URL('../../../backend/maijie_expense_api/data/expenseAccountingSubjects.json', import.meta.url)));
  assert.deepEqual(accountingCatalog, backend);
  const subjects = seedInformationCatalog('accounting-subjects');
  const categories = previewCategorySubjectLinks(seedInformationCatalog('expense-categories'), subjects, { revision: 0 });
  assert.equal(categories.items.length, 82);
  for (const item of categories.items) {
    const subject = subjects.items.find(row => row.id === item.accountingSubjectId);
    assert.ok(subject, item.name);
    assert.equal(categories.groups.find(row => row.id === item.groupId).name, subjects.groups.find(row => row.id === subject.groupId).name);
    assert.equal(subject.name, accountingCatalog.defaults[item.name]);
  }
  for (const [name, subject] of Object.entries({ 住宿: '差旅费-住宿费', '退票/改签': '差旅费-跨区交通费',
    里程补贴: '差旅费-私车公用补贴', 租车费: '差旅费-本地交通费', 餐费: '招待费', 产品安装: '产品安装及差旅费(内部)' })) {
    assert.equal(accountingCatalog.defaults[name], subject);
  }
});

test('default link preview fills old default blanks but preserves saved clears, custom links and unavailable subjects', () => {
  const subjects = seedInformationCatalog('accounting-subjects');
  const old = seedInformationCatalog('expense-categories');
  old.items.forEach(row => row.accountingSubjectId = '');
  const before = structuredClone(old);
  assert.ok(previewCategorySubjectLinks(old, subjects, { revision: 0 }).items.every(row => row.accountingSubjectId));
  assert.deepEqual(old, before);
  assert.ok(previewCategorySubjectLinks(old, subjects, { revision: 1 }).items.every(row => row.accountingSubjectId === ''));
  old.items[0].accountingSubjectId = 'custom-link';
  assert.equal(previewCategorySubjectLinks(old, subjects, { revision: 0 }).items[0].accountingSubjectId, 'custom-link');
  subjects.items.find(row => row.name === '差旅费-住宿费').enabled = false;
  old.items[0].accountingSubjectId = '';
  assert.equal(previewCategorySubjectLinks(old, subjects, { revision: 0 }).items[0].accountingSubjectId, '');
  const custom = structuredClone(old); custom.groups[0].name = '自定义差旅';
  assert.ok(previewCategorySubjectLinks(custom, subjects, { revision: 0 }).items.every(row => row.accountingSubjectId === ''));
});

test('application and approval use expanded defaults only for the unsaved default catalog', () => {
  const directory = { revision: 0, data: CATALOG_CATEGORY_DEFINITIONS, expenseCategorySubjectVersion: 1,
    expenseAccountingSubjectDefaults: { 飞机: '差旅费-跨区交通费' } };
  const options = subjectOptionsFor(directory);
  const defaults = subjectDefaultsFor(directory, {}, options);
  assert.ok(CATALOG_CATEGORY_DEFINITIONS.every(row => defaults[row.name]));
  assert.deepEqual(subjectDefaultsFor({ ...directory, revision: 1 }, {}, options), directory.expenseAccountingSubjectDefaults);
  assert.deepEqual(subjectDefaultsFor({ ...directory, data: [] }, {}, options), directory.expenseAccountingSubjectDefaults);
  assert.equal(subjectDefaultsFor(directory, {}, options.filter(row => row.value !== '差旅费-住宿费')).住宿, undefined);
  const previous = [{ id: 1, category: '飞机' }], next = [{ id: 1, category: '住宿' }];
  assert.equal(categorySubjectLinkNeedsBackend(next, previous, defaults, directory), true);
  assert.equal(categorySubjectLinkNeedsBackend(next, previous, defaults, { ...directory, expenseAccountingSubjectDefaults: defaults }), false);
  assert.equal(categorySubjectLinkNeedsBackend(previous, previous, defaults, directory), false);
  assert.equal(categorySubjectLinkNeedsBackend(next, previous, {}, directory), false);
});

test('all 82 expenses are assigned to the 18 accounting groups, including an empty office group', () => {
  const categories = seedInformationCatalog('expense-categories');
  const subjects = seedInformationCatalog('accounting-subjects');
  assert.deepEqual(categories.groups.map(row => row.name), subjects.groups.map(row => row.name));
  const counts = Object.fromEntries(categories.groups.map(group => [group.name, categories.items.filter(row => row.groupId === group.id).length]));
  assert.deepEqual(counts, { 差旅费: 11, 招待费用: 2, 销售费用: 3, 办事处费用: 0, 招投标费用: 1, 市场费用: 5,
    人事费用: 1, '行政&管理费用': 10, 资质费用: 3, 车辆费用: 3, 售后费用: 5, 生产费用: 4, 研发费用: 5,
    财务费用: 7, 固定资产: 1, 人工费用: 1, 安装费用: 1, 集成项目: 19 });
  assert.equal(categories.items.length, 82);
  for (const [name, group] of [['福利费', '人工费用'], ['招聘费', '人事费用'], ['招投标费用', '招投标费用'], ['产品安装', '安装费用']]) {
    assert.equal(categories.items.find(row => row.name === name).groupId, categories.groups.find(row => row.name === group).id);
  }
});

test('old default API responses preview new grouping without changing item rules or saved/custom catalogs', () => {
  const old = seedInformationCatalog('expense-categories');
  const travel = old.groups.find(row => row.name === '差旅费');
  travel.name = '差旅类';
  const welfare = old.items.find(row => row.name === '福利费');
  const personnel = old.groups.find(row => row.name === '人事费用');
  personnel.name = '人事类'; welfare.groupId = personnel.id;
  welfare.accountingSubjectId = 'keep-link'; welfare.description = '保留说明'; welfare.enabled = false;
  const before = structuredClone(old);
  const projected = previewExpenseCategoryGroups(old, 0);
  assert.deepEqual(old, before);
  assert.equal(projected.groups.length, 18);
  assert.equal(projected.groups[0].name, '差旅费');
  const projectedWelfare = projected.items.find(row => row.name === '福利费');
  assert.equal(projected.groups.find(row => row.id === projectedWelfare.groupId).name, '人工费用');
  for (const row of projected.items) {
    const { groupId, ...fields } = row;
    const { groupId: oldGroupId, ...oldFields } = old.items.find(entry => entry.id === row.id);
    assert.deepEqual(fields, oldFields);
  }
  const flattened = old.items.map(row => ({ ...row, group: old.groups.find(group => group.id === row.groupId).name }));
  assert.equal(effectiveExpenseCategories(flattened, { revision: 0 }).find(row => row.name === '福利费').group, '人工费用');
  assert.equal(effectiveExpenseCategories(flattened, { revision: 2 }), flattened);
  assert.equal(previewExpenseCategoryGroups(old, 1), old);
  assert.equal(previewExpenseCategoryGroups(old, undefined), old);
  const empty = { groups: [], items: [] };
  assert.equal(previewExpenseCategoryGroups(empty, 0), empty);
  const custom = structuredClone(old); custom.groups[0].name = '自定义差旅';
  assert.equal(previewExpenseCategoryGroups(custom, 0), custom);
  const disabled = structuredClone(old); disabled.groups[0].enabled = false;
  assert.equal(previewExpenseCategoryGroups(disabled, 0), disabled);
  const subset = { ...old, items: old.items.slice(0, 3) };
  assert.equal(previewExpenseCategoryGroups(subset, 0), subset);
});


test('subject saves carry link changes only and preserve unrelated category drafts', () => {
  const saved = { groups: [{ id: 'group', name: '分组' }], items: [
    { id: 'one', name: '费用一', accountingSubjectId: 'old' },
    { id: 'two', name: '费用二', accountingSubjectId: 'keep' },
    { id: 'three', name: '费用三', accountingSubjectId: 'old' }] };
  const draft = structuredClone(saved);
  draft.groups[0].name = '未保存分组';
  draft.items[0].accountingSubjectId = 'new'; draft.items[0].name = '未保存名称';
  draft.items[1].accountingSubjectId = ''; draft.items.pop();
  draft.items.push({ id: 'unsaved', name: '新分类', accountingSubjectId: 'new' });
  assert.deepEqual(categoryLinkChanges(draft, saved), [
    { id: 'one', accountingSubjectId: 'new' }, { id: 'two', accountingSubjectId: '' }]);
  const response = structuredClone(saved); response.items[0].accountingSubjectId = 'new'; response.items[1].accountingSubjectId = '';
  const merged = mergeSavedCategoryLinks(draft, response);
  assert.deepEqual(merged, draft);
  assert.deepEqual(categoryLinkChanges(merged, response), []);
  assert.notDeepEqual(merged, response);
});

test('subjects without third-level classifications use their terminal name, while explicit children win', async () => {
  const { subjectLeafCategories } = await import('./informationCatalogs.js');
  const subjects = seedInformationCatalog('accounting-subjects');
  const categories = previewCategorySubjectLinks(seedInformationCatalog('expense-categories'), subjects);
  const leaves = subjectLeafCategories(subjects, categories);
  const phone = subjects.items.find(row => row.name === '差旅费-电话费');
  assert.equal(leaves.find(row => row.subjectId === phone.id).name, '电话费');
  assert.equal(leaves.some(row => row.subjectId === subjects.items.find(row => row.name === '差旅费-跨区交通费').id), false);
  const explicit = { id: 'custom', name: '通讯账单', accountingSubjectId: phone.id, enabled: false };
  categories.items.push(explicit);
  assert.equal(subjectLeafCategories(subjects, categories).some(row => row.subjectId === phone.id), false);
});

test('automatic leaves preserve unique names, disabled subjects and explicit clears', async () => {
  const { subjectLeafCategories } = await import('./informationCatalogs.js');
  const subjects = { groups: [{ id: 'g', enabled: true }, { id: 'off', enabled: false }], items: [
    { id: 'a', name: '差旅费-电话费', groupId: 'g', enabled: true },
    { id: 'b', name: '办事处费用－电话费', groupId: 'g', enabled: true },
    { id: 'c', name: '办公费', groupId: 'g', enabled: true },
    { id: 'd', name: '停用', groupId: 'g', enabled: false },
    { id: 'e', name: '停用组', groupId: 'off', enabled: true },
  ] };
  const categories = { groups: [], items: [{ name: '办公费', accountingSubjectId: '' }] };
  assert.deepEqual(subjectLeafCategories(subjects, categories), [
    { subjectId: 'a', name: '差旅费-电话费' }, { subjectId: 'b', name: '办事处费用－电话费' },
  ]);
});


test('creating a subject classification preserves unrelated data and maps to the subject', () => {
  const subjects = { groups: [{ id: 'g', name: '差旅费', enabled: true }],
    items: [{ id: 's', name: '差旅费-电话费', groupId: 'g', enabled: true }] };
  const categories = { groups: [], items: [] };
  const result = addSubjectCategory(categories, subjects, 's', '电话费', 'phone');
  assert.deepEqual(categories, { groups: [], items: [] });
  assert.equal(result.items.length, 1);
  assert.equal(result.items[0].accountingSubjectId, 's');
  assert.equal(result.groups[0].name, '差旅费');
  assert.equal(result.items[0].requiresInvoice, true);
  assert.deepEqual(missingSubjectCategories(subjects, result), []);
  assert.equal(categoryCatalogChanged(result, categories), true);
  const linkOnly = structuredClone(result); linkOnly.items[0].accountingSubjectId = '';
  assert.equal(categoryCatalogChanged(linkOnly, result), false);
});

test('adding a supplementary classification materializes the implicit default only once', () => {
  const subjects = { groups: [{ id: 'g', name: '差旅费', enabled: true }],
    items: [{ id: 's', name: '差旅费-电话费', groupId: 'g', enabled: true }] };
  const result = addSubjectCategory({ groups: [], items: [] }, subjects, 's', '移动通信', 'mobile');
  assert.deepEqual(result.items.map(row => row.name), ['电话费', '移动通信']);
  assert.ok(result.items.every(row => row.accountingSubjectId === 's'));
  const next = addSubjectCategory(result, subjects, 's', '固定电话', 'landline');
  assert.deepEqual(next.items.map(row => row.name), ['电话费', '移动通信', '固定电话']);
  assert.equal(subjects.items.length, 1);
});

test('classification creation rejects duplicates, unavailable subjects and disabled groups', () => {
  const subjects = { groups: [{ id: 'g', name: '差旅费', enabled: true }], items: [
    { id: 's', name: '差旅费-电话费', groupId: 'g', enabled: true },
    { id: 't', name: '邮寄费', groupId: 'g', enabled: true }] };
  const empty = { groups: [], items: [] };
  for (const name of ['', '长'.repeat(65), '邮寄费'])
    assert.throws(() => addSubjectCategory(empty, subjects, 's', name, 'new'));
  const result = addSubjectCategory(empty, subjects, 's', '电话费', 'phone');
  assert.throws(() => addSubjectCategory(result, subjects, 's', '电话费', 'duplicate'), /已存在/);
  result.groups[0].enabled = false;
  assert.throws(() => addSubjectCategory(result, subjects, 's', '其它电话', 'other'), /已停用/);
  subjects.items[0].enabled = false;
  assert.throws(() => addSubjectCategory(empty, subjects, 's', '其它电话', 'other'), /已启用/);
});

test('every subject retains an explicit or unambiguous default classification', () => {
  const subjects = { groups: [{ id: 'g', name: '差旅费', enabled: true }],
    items: [{ id: 's', name: '电话费', groupId: 'g', enabled: true }] };
  const categories = addSubjectCategory({ groups: [], items: [] }, subjects, 's', '电话费', 'phone');
  categories.items[0].enabled = false;
  assert.deepEqual(missingSubjectCategories(subjects, categories), []);
  categories.items[0].accountingSubjectId = '';
  assert.deepEqual(missingSubjectCategories(subjects, categories).map(row => row.id), ['s']);
  subjects.items[0].name = '差旅费-电话费';
  assert.deepEqual(missingSubjectCategories(subjects, categories), []);
  subjects.items[0].name = '长'.repeat(65);
  assert.deepEqual(missingSubjectCategories(subjects, categories).map(row => row.id), ['s']);
});
