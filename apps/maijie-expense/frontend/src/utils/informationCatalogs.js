import accountingCatalog from '../data/expenseAccountingSubjects.json' with { type: 'json' };
import { effectiveExpenseCategories, EXPENSE_CATEGORY_GROUPS, isDefaultExpenseCategorySet } from './expenseCategories.js';

// Names are persisted as unique strings; ambiguous leaves retain their full path.
// Explicit children, including disabled children, suppress the automatic leaf.
export function subjectLeafCategories(subjects, categories) {
  const linked = new Set(categories.items.map(row => row.accountingSubjectId));
  const reserved = new Set(categories.items.map(row => row.name));
  const disabledGroups = new Set(categories.groups.filter(row => !row.enabled).flatMap(row => [row.id, row.name]));
  const candidates = subjects.items.filter(row => row.enabled && subjects.groups.some(group => group.id === row.groupId && group.enabled)
    && !linked.has(row.id) && !disabledGroups.has(row.groupId)
    && !disabledGroups.has(subjects.groups.find(group => group.id === row.groupId)?.name));
  const names = new Map(candidates.map(row => [row.id, row.name.split(/[-－—–]/).at(-1).trim() || row.name]));
  const counts = new Map();
  for (const name of names.values()) counts.set(name, (counts.get(name) || 0) + 1);
  return candidates.flatMap(row => {
    let name = names.get(row.id);
    if (reserved.has(name) || counts.get(name) > 1) name = row.name;
    if (reserved.has(name) || name.length > 64) return [];
    reserved.add(name);
    return [{ subjectId: row.id, name }];
  });
}

export function seedInformationCatalog(kind, categories) {
  const rows = kind === 'expense-categories'
    ? effectiveExpenseCategories(categories).filter(row => !row.legacyOnly)
    : Object.entries(accountingCatalog.groups).flatMap(([group, names]) => names.map(name => ({ name, group, enabled: true })));
  const defaults = kind === 'expense-categories' && !Array.isArray(categories) ? EXPENSE_CATEGORY_GROUPS : [];
  const groups = [...new Set([...defaults, ...rows.map(row => row.group || '其他类型')])].map((name, i) => ({ id: `group-${i}`, name, enabled: true }));
  return { groups, items: rows.map((row, i) => {
    const { group, ...item } = row;
    return { ...item, id: row.id || `subject-${i}`, groupId: groups.find(entry => entry.name === (group || '其他类型')).id };
  }) };
}

// Preview the regrouped default without writing to the production catalog.
export function previewExpenseCategoryGroups(data, revision) {
  if (revision !== 0 || data.groups.some(row => !row.enabled)) return data;
  const oldGroups = new Map(data.groups.map(row => [row.id, row]));
  const rows = data.items.map(row => ({ ...row, group: oldGroups.get(row.groupId)?.name }));
  if (data.groups.some(group => !rows.some(row => row.group === group.name) && !EXPENSE_CATEGORY_GROUPS.includes(group.name))) return data;
  const projected = effectiveExpenseCategories(rows, { revision });
  if (projected === rows || projected.length !== rows.length) return data;
  const groups = EXPENSE_CATEGORY_GROUPS.map((name, i) => data.groups.find(row => row.name === name)
    || { id: `group-expense-default-${i}`, name, enabled: true });
  if (projected.some(row => !groups.some(group => group.name === row.group))) return data;
  return { ...data, groups, items: projected.map(({ group, ...row }) => ({ ...row, groupId: groups.find(entry => entry.name === group).id })) };
}

export function subjectOptionsFor(directory, fallbackSubjects) {
  if (Array.isArray(directory?.expenseAccountingSubjectOptions)) return directory.expenseAccountingSubjectOptions;
  const groups = new Map(Object.entries(accountingCatalog.groups).flatMap(([group, names]) => names.map(name => [name, group])));
  return (directory?.expenseAccountingSubjects ?? fallbackSubjects ?? accountingCatalog.subjects)
    .map(label => ({ value: label, label, category: groups.get(label) || '其他科目' }));
}

export function subjectDefaultsFor(directory, fallbackDefaults, options) {
  const allowed = new Set(options.map(row => row.value));
  const previewDefaults = directory?.revision === 0 && isDefaultExpenseCategorySet(directory.data) ? accountingCatalog.defaults : {};
  return Object.fromEntries(Object.entries({ ...previewDefaults,
    ...(directory?.expenseAccountingSubjectDefaults ?? fallbackDefaults ?? accountingCatalog.defaults) })
    .filter(([, value]) => allowed.has(value)));
}

// Read-only compatibility for previewing links against the previous API.
export function previewCategorySubjectLinks(categories, subjects, { revision } = {}) {
  const groups = new Map(categories.groups.map(row => [row.id, row]));
  const defaultCatalog = revision === 0 && categories.groups.every(row => row.enabled)
    && isDefaultExpenseCategorySet(categories.items.map(row => ({ ...row, group: groups.get(row.groupId)?.name })));
  const ids = new Map(subjects.items.filter(row => row.enabled && subjects.groups.some(group => group.id === row.groupId && group.enabled))
    .map(row => [row.name, row.id]));
  return { ...categories, items: categories.items.map(row => {
    const inherited = ids.get(accountingCatalog.defaults[row.name]) || '';
    return { ...row, accountingSubjectId: defaultCatalog ? row.accountingSubjectId || inherited : row.accountingSubjectId ?? inherited };
  }) };
}

export function categorySubjectLinkNeedsBackend(items, previousItems, defaults, directory) {
  return items.some(item => {
    const previous = previousItems.find(row => String(row.id) === String(item.id));
    const expected = defaults[item.category];
    return previous && previous.category !== item.category && expected
      && (!(directory?.expenseCategorySubjectVersion >= 1) || directory.expenseAccountingSubjectDefaults?.[item.category] !== expected);
  });
}

// Only persisted categories can be linked from the subject editor. Other category
// fields stay in their own draft when the subject and its links are saved together.
export function categoryLinkChanges(categories, saved) {
  const previous = new Map(saved.items.map(row => [row.id, row.accountingSubjectId || '']));
  return categories.items.filter(row => previous.has(row.id) && (row.accountingSubjectId || '') !== previous.get(row.id))
    .map(row => ({ id: row.id, accountingSubjectId: row.accountingSubjectId || '' }));
}

export function mergeSavedCategoryLinks(draft, saved) {
  const links = new Map(saved.items.map(row => [row.id, row.accountingSubjectId || '']));
  return { ...draft, items: draft.items.map(row => links.has(row.id) ? { ...row, accountingSubjectId: links.get(row.id) } : row) };
}

// Keep default categories when an administrator adds another category to a subject.
export function addSubjectCategory(categories, subjects, subjectId, name, id) {
  const subject = subjects.items.find(row => row.id === subjectId);
  const parent = subjects.groups.find(row => row.id === subject?.groupId);
  if (!subject || !parent || !subject.enabled || !parent.enabled) throw new Error('请选择已启用的二级科目');
  name = String(name || '').trim();
  if (!name || name.length > 64) throw new Error('费用分类名称不能为空且不能超过 64 个字符');
  const leaves = subjectLeafCategories(subjects, categories);
  if (categories.items.some(row => row.name === name)
    || leaves.some(row => row.name === name && row.subjectId !== subjectId)) throw new Error('费用分类名称已存在，请使用其他名称');
  const result = structuredClone(categories);
  let group = result.groups.find(row => row.name === parent.name);
  if (group && !group.enabled) throw new Error('对应的费用分类分组已停用，请先启用后再新增');
  if (!group) {
    group = { id: `category-group-${id}`, name: parent.name, enabled: true };
    result.groups.push(group);
  }
  const leaf = leaves.find(row => row.subjectId === subjectId);
  const create = (categoryName, key) => ({ id: key, name: categoryName, groupId: group.id, enabled: true,
    code: key, description: '', requiresInvoice: true, documentType: '普通报销单', catalogVersion: 1, accountingSubjectId: subjectId });
  if (leaf && leaf.name !== name) result.items.push(create(leaf.name, `default-${id}`));
  result.items.push(create(name, id));
  return result;
}

export function missingSubjectCategories(subjects, categories) {
  // Disabled categories still count as maintained classifications, but remain unavailable to claims.
  const linked = new Set(categories.items.map(row => row.accountingSubjectId));
  const allSubjects = { groups: subjects.groups.map(row => ({ ...row, enabled: true })),
    items: subjects.items.map(row => ({ ...row, enabled: true })) };
  const defaults = new Set(subjectLeafCategories(allSubjects, { ...categories,
    groups: categories.groups.map(row => ({ ...row, enabled: true })) }).map(row => row.subjectId));
  return subjects.items.filter(row => !linked.has(row.id) && !defaults.has(row.id));
}

export function categoryCatalogChanged(categories, saved) {
  const withoutLinks = catalog => ({ ...catalog, items: catalog.items.map(({ accountingSubjectId, ...row }) => row) });
  return JSON.stringify(withoutLinks(categories)) !== JSON.stringify(withoutLinks(saved));
}
