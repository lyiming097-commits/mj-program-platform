import { matchesDirectorySearchKeyword, normalizeDirectorySearchKeyword } from '@platform-ui/directory-search.js';

const text = value => String(value ?? '').trim();
const list = value => Array.isArray(value) ? value : value == null ? [] : [value];

export function employeeSearchFields(employee = {}) {
  return {
    pinyin: employee.pinyin || '',
    pinyinInitials: employee.pinyinInitials || employee.pinyin_initials || '',
  };
}

function fields(item) {
  const row = item && typeof item === 'object' ? { ...item.employee, ...item } : { value: item, label: item };
  return {
    names: [row.name, row.rawName, row.displayName, row.label, row.businessperson, row.salesperson, row.searchText, ...list(row.searchNames)],
    ids: [row.userId, row.user_id, row.employeeId, row.id, row.value, row.valueKey, ...list(row.searchIds)],
    ...employeeSearchFields(row),
  };
}

export function matchesEmployeeSearch(keyword, employee) {
  const value = normalizeDirectorySearchKeyword(keyword);
  const search = fields(employee);
  // Mixed Chinese/pinyin is ordinary text, matching the platform directory contract.
  if (/[^a-z0-9\s'’-]/i.test(value)) return matchesDirectorySearchKeyword(value, { names: search.names, ids: search.ids });
  return matchesDirectorySearchKeyword(value, search);
}

function employeeIndex(employees = []) {
  const byId = new Map(), byName = new Map();
  for (const employee of employees) {
    const id = text(employee.userId || employee.user_id || employee.employeeId || employee.id);
    if (id) byId.set(id, employee);
    for (const name of new Set([employee.name, employee.rawName, employee.displayName, employee.businessperson, employee.salesperson].map(text).filter(Boolean))) {
      if (!byName.has(name)) byName.set(name, []);
      byName.get(name).push(employee);
    }
  }
  return { byId, byName };
}

function enrich(item, index) {
  const row = item && typeof item === 'object' ? item : { value: item, label: text(item) };
  const explicitId = text(row.userId || row.user_id || row.employeeId || row.employee?.userId || (row.name ? row.id : ''));
  const optionKey = text(row.value ?? row.id);
  const id = explicitId || (index.byId.has(optionKey) || (optionKey && row.label && optionKey !== text(row.label)) ? optionKey : '');
  // ID-backed choices never borrow another employee's pinyin because their names match.
  const matches = id ? [index.byId.get(id)].filter(Boolean)
    : index.byName.get(text(row.rawName || row.name || row.label || row.value)) || [];
  const search = fields(row);
  return {
    ...row,
    searchIds: [...search.ids, ...matches.map(employee => employee.userId || employee.id)],
    searchNames: [...search.names, ...matches.flatMap(employee => [employee.name, employee.rawName, employee.displayName])],
    pinyin: [...list(search.pinyin), ...matches.flatMap(employee => list(employee.pinyin))],
    pinyinInitials: [...list(search.pinyinInitials), ...matches.flatMap(employee => list(employee.pinyinInitials))],
  };
}

// Enrichment only decorates the caller's allowed choices; it never adds directory rows.
export function withEmployeeSearch(options, employees = []) {
  const index = employeeIndex(employees);
  return options.map(option => enrich(option, index));
}

export function filterEmployeeOptions(options, keyword, employees = []) {
  if (!text(keyword)) return options;
  const index = employeeIndex(employees);
  return options.filter(option => matchesEmployeeSearch(keyword, enrich(option, index)));
}

export function visitEmployeeSearchDirectory(visits = [], employees = []) {
  return [...employees, ...visits.filter(visit => visit.visitorSearch).map(visit => ({
    ...visit.visitorSearch,
    userId: visit.visitorUserId,
    name: visit.visitor,
  }))];
}
