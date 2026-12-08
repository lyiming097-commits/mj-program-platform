import catalog from '../data/expenseCategoryCatalog.json' with { type: 'json' };

export const EXPENSE_CATEGORY_CATALOG_VERSION = catalog.version;
export const EXPENSE_CATEGORY_GROUPS = catalog.groups.map(group => group.name);
export const COMMON_EXPENSE_CATEGORIES = catalog.common;
export const CATALOG_CATEGORY_DEFINITIONS = catalog.groups.flatMap(group => group.items.map(item => ({
  ...item, id: `expense-${item.code.toLowerCase()}`, group: group.name, enabled: true, description: '', catalogVersion: catalog.version,
})));
export const isMileageCategory = category => ['自驾油费补贴', '里程补贴'].includes(category);
export const NON_DEDUCTIBLE_CATEGORIES = new Set(['餐费', '业务招待费', '福利费', '娱乐费', '集成项目-其他费用-餐费', '集成项目-其他费用-商务招待费']);
export const FARE_FORMULA_EXCLUSIONS = new Set([...NON_DEDUCTIBLE_CATEGORIES, '自驾油费补贴', '里程补贴', '退票/改签']);

// “其他” was the old draft fallback, not a type in the current catalog.
export function expenseCategoryNeedsSelection(category) {
  return !String(category || '').trim() || String(category).trim() === '其他';
}

export function isDefaultExpenseCategorySet(configured) {
  if (!Array.isArray(configured) || configured.length !== CATALOG_CATEGORY_DEFINITIONS.length) return false;
  const previousGroups = { 差旅费: '差旅类', 人事费用: '人事类', 人工费用: '人事类', 安装费用: '成本类', 集成项目: '集成项目-其他费用', 招投标费用: '销售费用' };
  const byCode = new Map(configured.map(row => [row?.code, row]));
  return CATALOG_CATEGORY_DEFINITIONS.every(definition => {
    const row = byCode.get(definition.code);
    return row?.name === definition.name && Boolean(row.group) && [definition.group, previousGroups[definition.group]].includes(row.group);
  });
}

function previewDefaultCategoryGroups(configured, revision) {
  // Only project the complete, unsaved bundled catalog returned by an older
  // backend. Saved/custom directories must keep their own groups and order.
  if (revision !== 0 || !isDefaultExpenseCategorySet(configured)) return configured;
  const byCode = new Map(configured.map(row => [row.code, row]));
  return CATALOG_CATEGORY_DEFINITIONS.map(definition => ({ ...byCode.get(definition.code), group: definition.group }));
}

export function effectiveExpenseCategories(configured, { revision } = {}) {
  if (!Array.isArray(configured)) return CATALOG_CATEGORY_DEFINITIONS.map(row => ({ ...row }));
  if (!configured.length || configured.some(row => row?.catalogVersion === catalog.version)) return previewDefaultCategoryGroups(configured, revision);
  const old = new Map(configured.map(row => [row.name, row]));
  const names = new Set(CATALOG_CATEGORY_DEFINITIONS.map(row => row.name));
  return [...CATALOG_CATEGORY_DEFINITIONS.map(definition => {
    const previous = old.get(definition.name) || old.get(Object.keys(catalog.aliases).find(name => catalog.aliases[name] === definition.name && old.has(name))) || {};
    const overrides = Object.fromEntries(['enabled', 'requiresInvoice', 'description', 'documentType'].filter(key => key in previous).map(key => [key, previous[key]]));
    return { ...definition, ...overrides };
  }), ...configured.filter(row => !names.has(row.name)).map(row => ({ ...row, legacyOnly: true, catalogVersion: catalog.version, group: '历史类型' }))];
}

export function categoryGroupsFor(options, definitions = []) {
  const metadata = new Map([...CATALOG_CATEGORY_DEFINITIONS, ...definitions].map(row => [row.name, row.group]));
  const groups = new Map();
  for (const option of options) {
    const name = typeof option === 'string' ? option : option.value;
    const label = option?.group || metadata.get(name) || '其他类型';
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(name);
  }
  return Array.from(groups, ([label, values]) => ({ label, values }));
}

export function recognizedExpenseCategory(fields, allowed) {
  if (allowed.includes(fields.category)) return fields.category;
  const mapped = catalog.aliases[fields.category];
  if (mapped && allowed.includes(mapped)) return mapped;
  if (fields.category === '交通费') {
    const text = [fields.itemSummary, fields.invoiceType].join(' ');
    const target = /地铁|公交|公共交通/.test(text) ? '地铁/公交' : /出租车|网约车|打车|行程/.test(text) ? '打车' : '';
    if (allowed.includes(target)) return target;
  }
  return '';
}

export function expenseCategoryCompatibilityError(items, serverCategories, catalogVersion = 0) {
  // A current backend validates configured and historical types itself.
  if (catalogVersion >= EXPENSE_CATEGORY_CATALOG_VERSION) return "";
  const supported = new Set(serverCategories.filter(row => row.enabled !== false).map(row => row.name));
  return items.some(item => item.category && !supported.has(item.category))
    ? '新费用类型正在预览，配套后端发布后可保存；当前填写内容已保留。' : '';
}

// Older servers overwrite mileage amounts even on draft saves and unrelated row edits.
export function expenseAmountCompatibilityError(items, version = 0) {
  return version < 1 && items.some(item => isMileageCategory(item.category))
    ? "里程补贴金额保存规则待更新，当前修改已保留，请待配套后端发布后再保存。" : "";
}

export const expenseCalculationCategory = item => item.calculationCategory ?? item.category;
export const isRailExpenseCategory = category => category === "火车" || category === "高铁票";

export function fillExpenseAccountingSubject(item, defaults = {}, previousCategory = undefined, selectParent = false) {
  const mappedSubject = Object.hasOwn(defaults, item.category) ? defaults[item.category] : '';
  if (!String(mappedSubject || '').trim()) return;
  const categoryChanged = previousCategory !== undefined && previousCategory !== item.category;
  if (selectParent || categoryChanged || !String(item.accountingSubject || '').trim()) {
    item.accountingSubject = mappedSubject;
  }
}

export function selectExpenseCategory(item, category, defaults = {}, selectParent = false) {
  // The first selection establishes the calculation context. Later selections
  // are classification edits and must retain the original financial context.
  const previousCategory = item.category;
  if (!item.category && !item.calculationCategory) item.calculationCategory = category;
  else if (item.calculationCategory == null) item.calculationCategory = item.category;
  item.category = category;
  fillExpenseAccountingSubject(item, defaults, previousCategory, selectParent);
}
export function expenseCategoryEditCompatibilityError(items, version = 0) {
  return version < 1 && items.some(item => expenseCalculationCategory(item) !== item.category)
    ? "费用类型独立保存规则待更新，当前修改已保留，请待配套后端发布后再保存。" : "";
}
