import { apiDelete, apiFetchRaw, apiGet, apiPost, apiPut } from '@/api';
import { API_BASE_URL } from '@/config';
import { loadLoginSession } from '@/session';
import { customers, customerContacts, opportunities } from './mock-data_web.js';
import { collectMallOpportunityAmounts } from './mall-opportunity-amounts_web.js';
import { currentCustomer } from './customer-personnel_web.js';
import { hasLog, isSubmitted, submissionRequiredForEmployee } from './worklog-workbench_web.js';

function crmApiUrl(path) {
  return new URL(path, API_BASE_URL).toString();
}

const crmMemoryCache = new Map();
const crmResourceRevisions = new Map();

function attendanceRevisionKey({ year = '', month = '', templateOnly = false } = {}) {
  return templateOnly ? `attendance:template:${year}` : `attendance:${year}:${month}`;
}

const ATTENDANCE_TEMPLATE_LIBRARY_REVISION_KEY = 'attendance-template-library';

function crmCacheKey(name, params = {}) {
  const normalizedParams = Object.entries(params || {})
    .filter(([, value]) => value !== undefined && value !== null && value !== '')
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([key, value]) => `${key}=${String(value)}`)
    .join('&');
  const userId = String(loadLoginSession()?.userId || '').trim();
  return `${userId}:${name}:${normalizedParams}`;
}

function getCachedCrmValue(key, ttlMs) {
  const cached = crmMemoryCache.get(key);
  if (!cached) return null;
  if (Date.now() - cached.at > ttlMs) {
    crmMemoryCache.delete(key);
    return null;
  }
  return cached.value;
}

async function getCachedCrmRequest(key, ttlMs, loader) {
  const cached = getCachedCrmValue(key, ttlMs);
  if (cached) return cached;
  const promise = Promise.resolve().then(loader);
  crmMemoryCache.set(key, { at: Date.now(), value: promise });
  try {
    const value = await promise;
    crmMemoryCache.set(key, { at: Date.now(), value });
    return value;
  } catch (error) {
    crmMemoryCache.delete(key);
    throw error;
  }
}

function clearCrmMemoryCache(prefix = '') {
  const userId = String(loadLoginSession()?.userId || '').trim();
  const normalizedPrefix = prefix ? `${userId}:${prefix}` : `${userId}:`;
  [...crmMemoryCache.keys()].forEach(key => {
    if (!prefix || String(key).startsWith(normalizedPrefix)) crmMemoryCache.delete(key);
  });
}

async function parseJsonSafely(response) {
  try {
    return await response.json();
  } catch {
    return {};
  }
}

function responseFilename(response, fallback = '合同文件') {
  const disposition = String(response.headers.get('Content-Disposition') || '');
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1]);
    } catch {
      return utf8Match[1];
    }
  }
  const plainMatch = disposition.match(/filename="?([^";]+)"?/i);
  return plainMatch?.[1] || fallback;
}

function groupContacts(rows = []) {
  const map = new Map();
  rows.forEach(row => {
    const customerId = row.customerId || row.customer_id || '';
    if (!customerId) return;
    if (!map.has(customerId)) map.set(customerId, []);
    map.get(customerId).push({
      id: row.id,
      name: row.name || '',
      phone: row.phone || '',
      wechat: row.wechat || '',
      position: row.position || '',
    });
  });
  return map;
}

export function applyCrmState(state = {}) {
  const nextCustomers = Array.isArray(state.customers) ? state.customers.map(currentCustomer) : [];
  const nextDealerCustomers = Array.isArray(state.dealerCustomers) ? state.dealerCustomers.map(currentCustomer) : [];
  const nextOpportunities = Array.isArray(state.opportunities) ? state.opportunities : [];
  customers.splice(0, customers.length, ...nextCustomers);
  opportunities.splice(0, opportunities.length, ...nextOpportunities);
  customerContacts.clear();
  groupContacts(state.customerContacts || []).forEach((rows, customerId) => {
    customerContacts.set(customerId, rows);
  });
  return {
    customers: nextCustomers,
    dealerCustomers: nextDealerCustomers,
    contactsByCustomer: customerContacts,
    visits: Array.isArray(state.visits) ? state.visits : [],
    visitStats: Array.isArray(state.visitStats) ? state.visitStats : (Array.isArray(state.visits) ? state.visits : []),
    visitStatsEmployees: Array.isArray(state.visitStatsEmployees) ? state.visitStatsEmployees : [],
    opportunities: nextOpportunities,
    opportunityIntegrators: Array.isArray(state.opportunityIntegrators) ? state.opportunityIntegrators : [],
    opportunityCompetitors: Array.isArray(state.opportunityCompetitors) ? state.opportunityCompetitors : [],
    crmDepartments: Array.isArray(state.crmDepartments) ? state.crmDepartments : [],
    enabledCrmDepartments: Array.isArray(state.enabledCrmDepartments) ? state.enabledCrmDepartments : [],
    crmEditableOwnerNames: Array.isArray(state.crmEditableOwnerNames) ? state.crmEditableOwnerNames : [],
  };
}

export async function loadCrmState() {
  const state = await apiGet('/api/crm/state');
  return applyCrmState(state);
}

export async function loadCustomers(params = {}) {
  const data = await apiGet('/api/crm/customers', params);
  const nextCustomers = Array.isArray(data.items) ? data.items.map(currentCustomer) : [];
  if (Array.isArray(data.items)) {
    customers.splice(0, customers.length, ...nextCustomers);
  }
  return {
    customers: nextCustomers,
    ids: Array.isArray(data.ids) ? data.ids : [],
    total: Number(data.total || 0),
    page: Number(data.page || params.page || 1),
    pageSize: Number(data.pageSize || params.pageSize || 0),
    summary: data.summary || null,
    filterOptions: data.filterOptions || null,
    listCacheKey: data.listCacheKey || '',
    cacheHit: Boolean(data.cacheHit),
    crmDepartments: Array.isArray(data.crmDepartments) ? data.crmDepartments : [],
    enabledCrmDepartments: Array.isArray(data.enabledCrmDepartments) ? data.enabledCrmDepartments : [],
    crmEditableOwnerNames: Array.isArray(data.crmEditableOwnerNames) ? data.crmEditableOwnerNames : [],
  };
}

export async function loadCustomerNameOptions(params = {}) {
  const data = await apiGet('/api/crm/customers', {
    ...params,
    optionsOnly: 1,
    optionType: 'customerName',
  });
  return Array.isArray(data.filterOptions?.customers) ? data.filterOptions.customers : [];
}

export async function loadCustomerCategories() {
  const data = await apiGet('/api/crm/customer-categories');
  crmResourceRevisions.set('customer-categories', data.revision || '');
  return Array.isArray(data.items) ? data.items : [];
}

export async function saveCustomerCategories(items) {
  const data = await apiPost('/api/crm/customer-categories', { items, revision: crmResourceRevisions.get('customer-categories') || '' });
  crmResourceRevisions.set('customer-categories', data.revision || '');
  return Array.isArray(data.items) ? data.items : [];
}

export { loadRegionDirectory as loadCrmRegions } from './region-directory.js';

export async function loadCrmDealers(params = {}) {
  const data = await apiGet('/api/crm/dealers', params);
  return Array.isArray(data.items) ? data.items : [];
}

export async function loadCurrentCrmPermission(options) {
  return apiGet('/api/crm/permissions/current', null, options);
}

export async function loadCrmDashboard(params = {}) {
  return apiGet('/api/crm/dashboard', params);
}

export async function loadCompanyEntities() {
  const data = await apiGet('/api/crm/company-entities');
  return Array.isArray(data.items) ? data.items : [];
}

export async function loadCrmContracts(params = {}) {
  const data = await apiGet('/api/crm/contracts', params);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    total: Number(data.total || 0),
    page: Number(data.page || 1),
    pageSize: Number(data.pageSize || 20),
    totalPages: Number(data.totalPages || 1),
  };
}

export async function loadCrmContract(contractId) {
  const data = await apiGet(`/api/crm/contracts/${encodeURIComponent(contractId)}`);
  return data.item || null;
}

export function loadCustomerRelationsLedger(kind, params) {
  return apiGet(`/api/crm/workbench-customer-relations/${encodeURIComponent(kind)}`, params);
}

export async function createCrmContract(payload) {
  const data = await apiPost('/api/crm/contracts', payload);
  const item = data.item || null;
  if (item && data.opportunity) item.opportunity = data.opportunity;
  return item;
}

export async function updateCrmContract(contractId, payload) {
  const data = await apiPut(`/api/crm/contracts/${encodeURIComponent(contractId)}`, payload);
  const item = data.item || null;
  if (item && data.opportunity) item.opportunity = data.opportunity;
  return item;
}

export async function updateCrmContractWorkflow(contractId, action, payload = {}) {
  return updateCrmContract(contractId, { ...payload, action });
}

export async function previewCrmContractPdf(contractId, payload) {
  const response = await apiPost(
    `/api/crm/contracts/${encodeURIComponent(contractId)}/pdf-preview`,
    payload || {},
    { timeoutMs: 60000 },
  );
  return {
    previewUrl: String(response.previewUrl || ''),
    filename: String(response.filename || '销售合同预览.pdf'),
    expiresIn: Number(response.expiresIn || 0),
  };
}

export async function deleteCrmContract(contractId) {
  return apiDelete(`/api/crm/contracts/${encodeURIComponent(contractId)}`);
}

export async function loadCrmPermissions() {
  const data = await apiGet('/api/crm/permissions');
  crmResourceRevisions.set('permissions', data.revision || '');
  return data;
}

export async function loadCrmPermissionDirectory(params = {}) {
  const forceRefresh = String(params?.refresh ?? '').trim() === '1';
  const cacheKey = crmCacheKey('permission-directory');
  if (forceRefresh) clearCrmMemoryCache('permission-directory');
  const data = await getCachedCrmRequest(
    cacheKey,
    5 * 60 * 1000,
    () => apiGet('/api/crm/permissions/directory', forceRefresh ? { refresh: 1 } : {}),
  );
  crmResourceRevisions.set('auth-org', String(data.orgRevision ?? ''));
  return data;
}

export async function loadCrmSalesOrgSettings() {
  const data = await apiGet('/api/crm/sales-org');
  crmResourceRevisions.set('sales-org', data.salesOrgRevision || '');
  if (data.orgRevision != null) crmResourceRevisions.set('auth-org', String(data.orgRevision));
  return data;
}

export function loadCrmDepartedMembers() {
  return apiGet('/api/crm/sales-org/departed-members');
}

export async function loadCrmEmployeeDirectory() {
  return getCachedCrmRequest(
    crmCacheKey('employee-directory'),
    3 * 60 * 1000,
    () => apiGet('/api/crm/directory/employees'),
  );
}

export async function loadCrmSalespersonInfo() {
  const data = await apiGet('/api/crm/salesperson-info');
  crmResourceRevisions.set('sales-org', data.salesOrgRevision || '');
  return data;
}

export async function loadProcurementProcessingReport() {
  const data = await apiGet('/api/crm/procurement-processing-report', null, { timeoutMs: 45000 });
  return Array.isArray(data.items) ? data.items : [];
}

export async function saveCrmSalespersonPlannedRegions(items) {
  const data = await apiPost('/api/crm/salesperson-info', { items, revision: crmResourceRevisions.get('sales-org') || '' });
  crmResourceRevisions.set('sales-org', data.salesOrgRevision || '');
  return data;
}

export async function saveCrmSalesOrgSettings(salesOrgSettings) {
  const data = await apiPost('/api/crm/sales-org', {
    salesOrgSettings,
    revision: crmResourceRevisions.get('sales-org') || '',
    orgRevision: crmResourceRevisions.get('auth-org') || '',
  });
  crmResourceRevisions.set('sales-org', data.salesOrgRevision || '');
  clearCrmMemoryCache('employee-directory');
  return data;
}

export async function saveCrmPermissions(items, versions) {
  const data = await apiPost('/api/crm/permissions', {
    items,
    revision: versions?.revision ?? crmResourceRevisions.get('permissions') ?? '',
    orgRevision: versions?.orgRevision ?? crmResourceRevisions.get('auth-org') ?? '',
  });
  crmResourceRevisions.set('permissions', data.revision || '');
  clearCrmMemoryCache('employee-directory');
  return data;
}

export async function saveCustomer(customer) {
  const path = customer?.id && !customer?.isNew ? `/api/crm/customers/${encodeURIComponent(customer.id)}` : '/api/crm/customers';
  // Desktop no longer edits grades; omit legacy values carried by loaded records.
  const { level: _legacyLevel, ...payload } = customer || {};
  const data = await apiPost(path, payload);
  return currentCustomer(data.item);
}

export async function saveCustomerCategory(customerId, { categoryLevel1Id, categoryLevel2Id, updatedAt }) {
  const data = await apiPost(`/api/crm/customers/${encodeURIComponent(customerId)}`, {
    categoryOnly: true, categoryLevel1Id, categoryLevel2Id, updatedAt,
  });
  return currentCustomer(data.item);
}

export async function loadCustomer(customerId) {
  const data = await apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}`);
  const item = currentCustomer(data.item);
  if (item) {
    const index = customers.findIndex(customer => customer.id === item.id);
    if (index >= 0) {
      customers.splice(index, 1, item);
    } else {
      customers.unshift(item);
    }
  }
  return item;
}

const customerPortraitPath = customerId => `/api/crm/customers/${encodeURIComponent(customerId)}/portrait`;

export const loadCustomerPortrait = customerId => apiGet(customerPortraitPath(customerId));
export const saveCustomerPortrait = (customerId, portrait, revision) => apiPost(customerPortraitPath(customerId), { portrait, revision });
export const loadCustomerCompanyRating = customerId => apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}/company-rating`);
export const saveCustomerCompanyRating = (customerId, profile, revision) => apiPost(`/api/crm/customers/${encodeURIComponent(customerId)}/company-rating`, { profile, revision });

export async function uploadCustomerPortraitAttachment(customerId, productKey, file, revision) {
  const body = new FormData();
  body.append('productKey', productKey);
  body.append('revision', revision);
  body.append('file', file);
  const response = await apiFetchRaw(`${customerPortraitPath(customerId)}/attachments`, { method: 'POST', body }, null, { timeoutMs: 60000 });
  return parseJsonSafely(response);
}

export async function downloadCustomerPortraitAttachment(customerId, attachmentId) {
  const response = await apiFetchRaw(`${customerPortraitPath(customerId)}/attachments/${encodeURIComponent(attachmentId)}`, {}, null, { timeoutMs: 60000 });
  return { blob: await response.blob(), filename: responseFilename(response, '客户画像附件') };
}

export const deleteCustomerPortraitAttachment = (customerId, attachmentId, revision) =>
  apiDelete(`${customerPortraitPath(customerId)}/attachments/${encodeURIComponent(attachmentId)}`, { body: { revision } });

export async function setCustomerBusinessLock(customer, locked) {
  const data = await apiPost(`/api/crm/customers/${encodeURIComponent(customer.id)}/business-lock`, {
    locked, updatedAt: customer.updatedAt,
  });
  const item = currentCustomer(data.item);
  const index = customers.findIndex(row => row.id === item.id);
  if (index >= 0) customers.splice(index, 1, item);
  clearCrmMemoryCache('customer');
  return item;
}

export async function loadOpportunity(opportunityId) {
  const data = await apiGet(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}`);
  const item = data.item;
  if (item) {
    const index = opportunities.findIndex(opportunity => opportunity.id === item.id);
    if (index >= 0) {
      opportunities.splice(index, 1, item);
    } else {
      opportunities.unshift(item);
    }
  }
  return {
    item,
    integrators: Array.isArray(data.integrators) ? data.integrators : [],
    competitors: Array.isArray(data.competitors) ? data.competitors : [],
  };
}

export async function loadOpportunitySolutionProducts(opportunityId) {
  return apiGet(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}/solution-products`);
}

export async function openOrCreateMallSolution(opportunityId) {
  const response = await apiPost(`/api/maijie-mall/integrations/crm/opportunities/${encodeURIComponent(opportunityId)}/open-solution`, {});
  return response.data;
}

export function loadMallOpportunityAmounts() {
  return collectMallOpportunityAmounts(() => apiGet('/api/crm/opportunities/mall-amounts'));
}

export async function deleteCustomer(customerId) {
  const data = await apiDelete(`/api/crm/customers/${encodeURIComponent(customerId)}`);
  return { ...data, item: currentCustomer(data.item) };
}

export async function loadDeletedCustomers() {
  const data = await apiGet('/api/crm/customers?onlyDeleted=1');
  return Array.isArray(data.items) ? data.items.map(currentCustomer) : [];
}

export async function restoreCustomer(customerId) {
  const data = await apiPost(`/api/crm/customers/${encodeURIComponent(customerId)}`, { restore: true });
  return currentCustomer(data.item);
}

export async function transferCustomers({ customerIds, ownerUserId, owner, department, departmentId }) {
  const data = await apiPost('/api/crm/customers/bulk-transfer', {
    customerIds,
    ownerUserId,
    owner,
    department,
    departmentId,
  });
  return { ...data, items: (data.items || []).map(currentCustomer) };
}

export async function loadCustomerContacts(customerId) {
  const data = await apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`);
  crmResourceRevisions.set(`customer-contacts:${customerId}`, data.revision || '');
  customerContacts.set(customerId, data.items || []);
  return data.items || [];
}

export async function saveCustomerContacts(customerId, contacts, options = {}) {
  const customer = options.customer?.id === customerId ? options.customer : null;
  const expectedUpdatedAt = customer?.updatedAt;
  const revisionKey = `customer-contacts:${customerId}`;
  if (!crmResourceRevisions.get(revisionKey)) {
    const current = await apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`);
    crmResourceRevisions.set(revisionKey, current.revision || '');
  }
  const body = { items: contacts, revision: crmResourceRevisions.get(revisionKey) || '' };
  if (expectedUpdatedAt) body.updatedAt = expectedUpdatedAt;
  if (Array.isArray(options.deleteIds)) {
    body.deleteIds = options.deleteIds;
  }
  const data = await apiPost(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`, body);
  crmResourceRevisions.set(revisionKey, data.revision || '');
  customerContacts.set(customerId, data.items || []);
  // Only advance the exact customer snapshot checked by this request. Never
  // adopt a newer revision from a GET/409 or replace unrelated unsaved fields.
  if (expectedUpdatedAt && customer.updatedAt === expectedUpdatedAt
      && data.customer?.id === customerId && data.customer.updatedAt) {
    customer.updatedAt = data.customer.updatedAt;
    customer.contact = data.customer.contact;
    customer.phone = data.customer.phone;
  }
  return data.items || [];
}

export async function saveVisit(visit) {
  if (!visit?.id) {
    throw new Error('电脑端不支持登记拜访，请在手机端完成定位和拍照后提交');
  }
  const path = visit?.id ? `/api/crm/visits/${encodeURIComponent(visit.id)}` : '/api/crm/visits';
  const data = await apiPost(path, visit);
  return data.item;
}

export async function deleteVisit(visitId) {
  const data = await apiDelete(`/api/crm/visits/${encodeURIComponent(visitId)}`);
  return data.item;
}

export async function restoreVisit(visitId) {
  const data = await apiPost(`/api/crm/visits/${encodeURIComponent(visitId)}`, { restore: true });
  return data.item;
}

export async function loadVisits(params = {}) {
  const data = await apiGet('/api/crm/visits', params);
  const nextVisits = Array.isArray(data.items) ? data.items : [];
  if (params.page !== undefined || params.pageSize !== undefined) {
    return {
      visits: nextVisits,
      items: nextVisits,
      total: Number(data.total || 0),
      page: Number(data.page || params.page || 1),
      pageSize: Number(data.pageSize || params.pageSize || 0),
      filterOptions: data.filterOptions || null,
      listCacheKey: data.listCacheKey || '',
      cacheHit: Boolean(data.cacheHit),
      crmDepartments: Array.isArray(data.crmDepartments) ? data.crmDepartments : [],
      enabledCrmDepartments: Array.isArray(data.enabledCrmDepartments) ? data.enabledCrmDepartments : [],
    };
  }
  return nextVisits;
}

function workLogRevisionKey(employeeUserId, workDate) {
  return `work-log:${String(employeeUserId || '').trim()}:${String(workDate || '').trim()}`;
}

function workLogPath(employeeUserId, workDate, suffix = '') {
  const base = `/api/crm/work-logs/${encodeURIComponent(employeeUserId)}/${encodeURIComponent(workDate)}`;
  return suffix ? `${base}/${suffix.replace(/^\/+/, '')}` : base;
}

export const loadWorkLogCompanyRating = (employee, day, customerId) => apiGet(workLogPath(employee, day, 'company-rating'), { customerId });
export const saveWorkLogCompanyRating = (employee, day, payload) => apiPost(workLogPath(employee, day, 'company-rating'), payload);
export const loadWorkLogConsultations = (employee, day) => apiGet(workLogPath(employee, day, 'consultations'));
export const saveWorkLogConsultation = (employee, day, payload) => apiPost(workLogPath(employee, day, 'consultations'), payload);
export async function loadWorkLogReviewQueue({ includeSubmissionPolicy = false, ...params } = {}) {
  const data = await apiGet('/api/crm/work-logs/review-queue', params);
  if (!includeSubmissionPolicy || params.capabilitiesOnly || !data.canReviewTeam || data.submissionCalendarAvailable === true) return data;
  // Preview uses existing authenticated APIs until the calendar policy is deployed.
  const settings = data.submissionPolicyAvailable === true ? null : await loadAttendanceGroupSettings({ year: params.year, month: params.month });
  const people = data.people || [];
  const userIds = [...new Set([...people.map(person => person.userId), ...(data.items || []).map(row => row.employeeUserId)].filter(Boolean))];
  const monthlyRequired = userId => settings ? submissionRequiredForEmployee(settings.items, userId)
    : people.find(person => person.userId === userId)?.logSubmissionRequired !== false;
  const nonWorkdays = new Map();
  for (let index = 0; index < userIds.length; index += 3) {
    await Promise.all(userIds.slice(index, index + 3).map(async userId => {
      nonWorkdays.set(userId, new Set(await workLogNonWorkdays({ ...params, employeeUserId: userId, required: monthlyRequired(userId) })));
    }));
  }
  const required = row => monthlyRequired(row.employeeUserId) && row.logSubmissionRequired !== false
    && !nonWorkdays.get(row.employeeUserId)?.has(String(row.workDate || row.date || '').slice(0, 10));
  return { ...data, submissionPolicyAvailable: true, submissionCalendarAvailable: true,
    people: people.map(person => ({ ...person, logSubmissionRequired: monthlyRequired(person.userId) })),
    items: (data.items || []).map(row => ({ ...row, logSubmissionRequired: required(row),
      missingLog: required(row) && Boolean(row.missingLog),
      needsReview: Boolean(row.needsReview) && (required(row) || isSubmitted(row)),
    })).filter(row => row.logSubmissionRequired || hasLog(row)),
  };
}

async function workLogNonWorkdays({ employeeUserId, year, month, required, data = {} }) {
  if (required === false) return [];
  if (data.submissionCalendarAvailable === true && Array.isArray(data.nonWorkdays)) return data.nonWorkdays;
  const monthText = `${year}-${String(month).padStart(2, '0')}`;
  const result = await loadVisitNonWorkdays({ visitorUserId: employeeUserId, month: monthText });
  if (result.error) throw new Error('休息日读取失败，无法确定应交日志日期，请重试');
  return result.items.filter(date => String(date).startsWith(`${monthText}-`));
}
export const loadWorkLogReview = (employee, day, params = {}) => apiGet(workLogPath(employee, day, 'review'), params);
export const reviewWorkLog = (employee, day, payload) => apiPost(workLogPath(employee, day, 'review'), payload);
export const loadWorkLogComments = (employee, day, params = {}) => apiGet(workLogPath(employee, day, 'comments'), params);
export const loadWorkLogCommentHistory = params => apiGet('/api/crm/work-log-comments/history', params);
export const loadWorkLogCommentCalendar = params => apiGet('/api/crm/work-log-comments/calendar', params);
export const loadVisitSalesProgress = params => apiGet('/api/crm/visits/sales-progress', params);
export const markWorkLogCommentsRead = (employee, day, commentIds) => apiPost(workLogPath(employee, day, 'comments/read'), { commentIds });
export const createWorkLogComment = (employee, day, payload) => apiPost(workLogPath(employee, day, 'comments'), payload);
export async function downloadWorkLogReviewAttachment(employee, day, snapshotId, attachmentId) {
  const query = new URLSearchParams({ snapshotId: String(snapshotId), attachmentId });
  const response = await apiFetchRaw(`${workLogPath(employee, day, 'review')}?${query}`, {}, null, { timeoutMs: 60000 });
  return { blob: await response.blob(), filename: responseFilename(response, '日志历史附件') };
}

function storeWorkLogRevision(employeeUserId, workDate, revision) {
  if (revision === undefined || revision === null) return;
  crmResourceRevisions.set(workLogRevisionKey(employeeUserId, workDate), String(revision));
}

function workLogMutationBody(employeeUserId, workDate, payload = {}) {
  const revision = payload.revision ?? crmResourceRevisions.get(workLogRevisionKey(employeeUserId, workDate)) ?? '';
  return { ...payload, revision: String(revision) };
}

export async function loadWorkLogMonthSummary({ employeeUserId, year, month, reportedToMe = false, includeSubmissionPolicy = false } = {}) {
  const data = await apiGet('/api/crm/work-logs', {
    ...(reportedToMe ? { reportedToMe: 1 } : { employeeUserId }),
    ...(includeSubmissionPolicy ? { includeSubmissionPolicy: 1 } : {}),
    year,
    month,
    statusOnly: 1,
  });
  let required = data.logSubmissionRequired;
  if (includeSubmissionPolicy && !reportedToMe && typeof required !== 'boolean') {
    const settings = await loadAttendanceGroupSettings({ year, month });
    required = submissionRequiredForEmployee(settings.items, data.employeeUserId || employeeUserId);
  }
  const nonWorkdays = includeSubmissionPolicy && !reportedToMe
    ? await workLogNonWorkdays({ employeeUserId: data.employeeUserId || employeeUserId, year, month, required, data }) : [];
  const restDates = new Set(nonWorkdays);
  return {
    items: (Array.isArray(data.items) ? data.items : []).map(row => ({ ...row,
      ...(!reportedToMe && typeof required === 'boolean' ? { logSubmissionRequired: required && row.logSubmissionRequired !== false
        && !restDates.has(String(row.workDate || row.date || '').slice(0, 10)) } : {}),
    })),
    logSubmissionRequired: required,
    nonWorkdays,
    employeeUserId: String(data.employeeUserId || employeeUserId || ''),
    year: Number(data.year || year || 0),
    month: Number(data.month || month || 0),
    reportedToMe: Boolean(data.reportedToMe ?? reportedToMe),
    reportedToMeCount: Math.max(0, Number(data.reportedToMeCount || 0)),
    commentUnreadAvailable: data.commentUnreadAvailable === true,
  };
}

export async function loadWorkLog(employeeUserId, workDate) {
  const data = await apiGet(workLogPath(employeeUserId, workDate));
  storeWorkLogRevision(employeeUserId, workDate, data.revision);
  return {
    exists: Boolean(data.exists),
    created: Boolean(data.created),
    item: data.item || null,
    people: Array.isArray(data.people) ? data.people : [],
    customers: Array.isArray(data.customers) ? data.customers : [],
    history: data.history && typeof data.history === 'object' ? data.history : {},
    revision: String(data.revision ?? ''),
  };
}

export async function searchWorkLogCustomers(employeeUserId, query = '', limit = 50, workDate = '') {
  const data = await apiGet('/api/crm/work-logs/customers', {
    employeeUserId,
    workDate,
    q: String(query || '').trim(),
    limit: Math.max(1, Math.min(100, Number(limit) || 50)),
  });
  return {
    items: Array.isArray(data.items) ? data.items : [],
    hasMore: Boolean(data.hasMore),
  };
}

export async function loadWorkLogCustomerContext(employeeUserId, workDate, customerId) {
  return apiGet(workLogPath(employeeUserId, workDate, 'customer-context'), { customerId });
}

export async function manageWorkLogContacts(employeeUserId, workDate, payload) {
  return apiPost(workLogPath(employeeUserId, workDate, 'customer-contacts'), payload);
}

export async function saveWorkLog(employeeUserId, workDate, payload = {}) {
  const data = await apiPost(
    workLogPath(employeeUserId, workDate),
    workLogMutationBody(employeeUserId, workDate, payload),
  );
  storeWorkLogRevision(employeeUserId, workDate, data.revision);
  return {
    exists: data.exists !== false,
    created: Boolean(data.created),
    item: data.item || null,
    people: Array.isArray(data.people) ? data.people : [],
    customers: Array.isArray(data.customers) ? data.customers : [],
    savedDetailId: String(data.savedDetailId || ''),
    revision: String(data.revision ?? ''),
  };
}

export async function deleteWorkLog(employeeUserId, workDate, revision = undefined) {
  const body = workLogMutationBody(employeeUserId, workDate, revision === undefined ? {} : { revision });
  const data = await apiDelete(workLogPath(employeeUserId, workDate), { body });
  storeWorkLogRevision(employeeUserId, workDate, data.revision);
  return data;
}

export async function loadWorkLogAttachments(employeeUserId, workDate) {
  const data = await apiGet(workLogPath(employeeUserId, workDate, 'attachments'));
  storeWorkLogRevision(employeeUserId, workDate, data.revision);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    attachments: Array.isArray(data.attachments) ? data.attachments : (Array.isArray(data.items) ? data.items : []),
    revision: String(data.revision ?? ''),
  };
}

export async function uploadWorkLogAttachments(employeeUserId, workDate, files, {
  section = 'other',
  visitDetailId = '',
  slotKey = '',
  revision = undefined,
} = {}) {
  const formData = new FormData();
  Array.from(files || []).forEach(file => formData.append('files', file));
  formData.append('section', String(section || 'other'));
  if (visitDetailId) formData.append('visitDetailId', String(visitDetailId));
  if (slotKey) formData.append('slotKey', String(slotKey));
  formData.append(
    'revision',
    String(revision ?? crmResourceRevisions.get(workLogRevisionKey(employeeUserId, workDate)) ?? ''),
  );
  const response = await apiFetchRaw(workLogPath(employeeUserId, workDate, 'attachments'), {
    method: 'POST',
    body: formData,
  }, null, { timeoutMs: 60000 });
  const data = await parseJsonSafely(response);
  storeWorkLogRevision(employeeUserId, workDate, data.revision);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    attachments: Array.isArray(data.attachments) ? data.attachments : null,
    item: data.item || null,
    revision: String(data.revision ?? ''),
  };
}

export async function downloadWorkLogAttachment(employeeUserId, workDate, attachmentId) {
  const response = await apiFetchRaw(
    workLogPath(employeeUserId, workDate, `attachments/${encodeURIComponent(attachmentId)}`),
    {},
    null,
    { timeoutMs: 60000 },
  );
  return {
    blob: await response.blob(),
    filename: responseFilename(response, '工作日志附件'),
  };
}

export async function deleteWorkLogAttachment(employeeUserId, workDate, attachmentId, revision = undefined) {
  const body = workLogMutationBody(employeeUserId, workDate, revision === undefined ? {} : { revision });
  const data = await apiDelete(
    workLogPath(employeeUserId, workDate, `attachments/${encodeURIComponent(attachmentId)}`),
    { body },
  );
  storeWorkLogRevision(employeeUserId, workDate, data.revision);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    attachments: Array.isArray(data.attachments) ? data.attachments : null,
    revision: String(data.revision ?? ''),
  };
}

export async function markWorkLogReportRead(employeeUserId, workDate, targetUserId, revision = '') {
  return apiPost(
    workLogPath(employeeUserId, workDate, `reports/${encodeURIComponent(targetUserId)}/read`),
    { revision: String(revision || '') },
  );
}

export async function replyWorkLogReport(employeeUserId, workDate, targetUserId, content, revision = '') {
  return apiPost(
    workLogPath(employeeUserId, workDate, `reports/${encodeURIComponent(targetUserId)}/reply`),
    {
      revision: String(revision || ''),
      content: String(content || '').trim(),
    },
  );
}

export async function markWorkLogOwnerRepliesRead(employeeUserId, workDate) {
  return apiPost(workLogPath(employeeUserId, workDate, 'owner-replies/read'), {});
}

export async function loadVisitStats(params = {}) {
  const data = await apiGet('/api/crm/visits', { ...params, statsOnly: 1 });
  return {
    items: Array.isArray(data.items) ? data.items : [],
    visitStatsEmployees: Array.isArray(data.visitStatsEmployees) ? data.visitStatsEmployees : [],
  };
}

export const loadCustomerCompletionProgress = customerId => apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}/completion-progress`);
export const loadCustomerCompletionQueue = (params = {}) => apiGet('/api/crm/customer-completion', params);

export async function loadVisitAttendance(params = {}) {
  const data = await apiGet('/api/crm/visits/attendance', params);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    leaves: Array.isArray(data.leaves) ? data.leaves : [],
  };
}

export async function syncTodayVisitAttendance() {
  return apiPost('/api/crm/visits/attendance/sync-today', {}, { timeoutMs: 60000 });
}

export async function syncUserTodayVisitAttendance(visitorUserId) {
  return apiPost('/api/crm/visits/attendance/sync-user-today', { visitorUserId }, { timeoutMs: 15000 });
}

export async function loadUserTodayVisitAttendanceSyncStatus(visitorUserId) {
  return apiGet('/api/crm/visits/attendance/sync-user-today', { visitorUserId });
}

export async function loadTodayVisitAttendanceSyncStatus() {
  return apiGet('/api/crm/visits/attendance/sync-today');
}

export async function loadVisitNonWorkdays(params = {}) {
  const data = await apiGet('/api/crm/visits/non-workdays', params);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    abnormalItems: Array.isArray(data.abnormalItems) ? data.abnormalItems : [],
    attendanceItems: Array.isArray(data.attendanceItems) ? data.attendanceItems : [],
    leaveItems: Array.isArray(data.leaveItems) ? data.leaveItems : [],
    source: data.source || '',
    error: data.error || '',
  };
}

export async function loadVisitNonWorkdaysBatch({ visitorUserIds, month }) {
  const data = await apiGet('/api/crm/visits/non-workdays', {
    visitorUserIds: [...new Set(visitorUserIds)].join(','), month,
  }, { timeoutMs: 30000 });
  if (data.scheduleBatchAvailable !== true || !data.itemsByUser || typeof data.itemsByUser !== 'object') {
    throw new Error('排班批量查询暂不可用，请刷新后重试');
  }
  return data;
}

export async function loadVisitAttendanceAbnormal(params = {}) {
  const data = await apiGet('/api/crm/visits/attendance/abnormal', params);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    source: data.source || '',
    error: data.error || '',
  };
}

export async function loadVisitAttendanceAbnormalSummary(params = {}) {
  const data = await apiGet('/api/crm/visits/attendance/abnormal-summary', params);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    source: data.source || '',
    errors: data.errors || {},
  };
}

export async function saveVisitAttendanceAbnormalRemark(payload = {}) {
  return apiPost('/api/crm/visits/attendance/abnormal', payload);
}

export async function loadAttendanceGroupSettings(params = {}) {
  const data = await apiGet('/api/crm/attendance-group-settings', params);
  crmResourceRevisions.set(attendanceRevisionKey(params), data.revision || '');
  return {
    year: data.year || '',
    month: data.month || '',
    months: Array.isArray(data.months) ? data.months : [],
    items: Array.isArray(data.items) ? data.items : [],
    departments: Array.isArray(data.departments) ? data.departments : [],
    attendanceGroups: Array.isArray(data.attendanceGroups) ? data.attendanceGroups : [],
    template: data.template || null,
    revision: data.revision || '',
  };
}

export async function saveAttendanceGroupSettings(items, template = null, options = {}) {
  const revisionKey = attendanceRevisionKey(options);
  const data = await apiPost('/api/crm/attendance-group-settings', {
    items,
    template,
    year: options.year,
    month: options.month,
    templateOnly: options.templateOnly ? 1 : 0,
    revision: crmResourceRevisions.get(revisionKey) || '',
  });
  crmResourceRevisions.set(revisionKey, data.revision || '');
  return {
    ok: Boolean(data.ok),
    year: data.year || '',
    month: data.month || '',
    months: Array.isArray(data.months) ? data.months : [],
    items: Array.isArray(data.items) ? data.items : [],
    departments: Array.isArray(data.departments) ? data.departments : [],
    attendanceGroups: Array.isArray(data.attendanceGroups) ? data.attendanceGroups : [],
    template: data.template || null,
    revision: data.revision || '',
  };
}

function attendanceTemplateCollection(data = {}) {
  return {
    items: Array.isArray(data.items) ? data.items : [],
    item: data.item || null,
    defaultTemplateId: String(data.defaultTemplateId || ''),
    revision: data.revision || '',
  };
}

function storeAttendanceTemplateMutationRevision(revision) {
  const value = revision || '';
  crmResourceRevisions.set(ATTENDANCE_TEMPLATE_LIBRARY_REVISION_KEY, value);
}

export async function loadAttendanceGroupTemplates() {
  const data = await apiGet('/api/crm/attendance-group-templates');
  crmResourceRevisions.set(ATTENDANCE_TEMPLATE_LIBRARY_REVISION_KEY, data.revision || '');
  return attendanceTemplateCollection(data);
}

export async function createAttendanceGroupTemplate(payload = {}) {
  const data = await apiPost('/api/crm/attendance-group-templates', {
    ...payload,
    revision: crmResourceRevisions.get(ATTENDANCE_TEMPLATE_LIBRARY_REVISION_KEY) || '',
  });
  storeAttendanceTemplateMutationRevision(data.revision);
  return attendanceTemplateCollection(data);
}

export async function updateAttendanceGroupTemplate(templateId, payload = {}) {
  const data = await apiPut(`/api/crm/attendance-group-templates/${encodeURIComponent(templateId)}`, {
    ...payload,
    revision: crmResourceRevisions.get(ATTENDANCE_TEMPLATE_LIBRARY_REVISION_KEY) || '',
  });
  storeAttendanceTemplateMutationRevision(data.revision);
  return attendanceTemplateCollection(data);
}

export async function setDefaultAttendanceGroupTemplate(templateId) {
  const data = await apiPost(`/api/crm/attendance-group-templates/${encodeURIComponent(templateId)}/set-default`, {
    revision: crmResourceRevisions.get(ATTENDANCE_TEMPLATE_LIBRARY_REVISION_KEY) || '',
  });
  storeAttendanceTemplateMutationRevision(data.revision);
  return attendanceTemplateCollection(data);
}

export async function deleteAttendanceGroupTemplate(templateId) {
  const data = await apiDelete(`/api/crm/attendance-group-templates/${encodeURIComponent(templateId)}`, {
    body: {
      revision: crmResourceRevisions.get(ATTENDANCE_TEMPLATE_LIBRARY_REVISION_KEY) || '',
    },
  });
  storeAttendanceTemplateMutationRevision(data.revision);
  return attendanceTemplateCollection(data);
}

export async function loadOpportunities(params = {}) {
  const data = await apiGet('/api/crm/opportunities', params);
  const viewMode = String(params.view || '').toLowerCase();
  const boardLite = viewMode === 'board';
  const detailLite = boardLite || viewMode === 'list-lite';
  const nextOpportunities = (Array.isArray(data.items) ? data.items : []).map(item => (
    detailLite ? { ...item, isBoardLite: boardLite, isDetailLite: true } : item
  ));
  if (params.customerId) {
    const customerId = String(params.customerId);
    opportunities.splice(
      0,
      opportunities.length,
      ...opportunities.filter(opportunity => opportunity.customerId !== customerId),
      ...nextOpportunities,
    );
  } else {
    opportunities.splice(0, opportunities.length, ...nextOpportunities);
  }
  return {
    items: nextOpportunities,
    opportunityIntegrators: Array.isArray(data.opportunityIntegrators) ? data.opportunityIntegrators : [],
    opportunityCompetitors: Array.isArray(data.opportunityCompetitors) ? data.opportunityCompetitors : [],
    procurementPools: data.procurementPools || {},
  };
}

// The log summary must not replace the shared opportunity list with a three-row page.
export async function loadRecentCustomerOpportunities(customerId) {
  if (!customerId) return [];
  const data = await apiGet('/api/crm/opportunities', { customerId, view: 'list-lite', page: 1, pageSize: 3 });
  return (Array.isArray(data.items) ? data.items : [])
    .filter(item => !item.deleted && !item.deletedAt && item.customerId === customerId)
    .sort((left, right) => (Date.parse(right.updatedAt) || 0) - (Date.parse(left.updatedAt) || 0) || String(left.id).localeCompare(String(right.id)))
    .slice(0, 3);
}

// Read only the review-stage candidates without replacing the shared board store.
// The server supplies canContractReview for the effective user; do not infer it from roles.
export async function loadHomeContractReviews() {
  const data = await apiGet('/api/crm/opportunities', { view: 'list-lite', q: '待审合同' });
  if (!Array.isArray(data?.items)) throw new Error('待审批合同读取失败');
  return data.items;
}

export async function loadOpportunityCount(params = {}) {
  const data = await apiGet('/api/crm/opportunities', { ...params, countOnly: 1 });
  return Number(data.total || 0);
}

export async function exportSolutionProducts(params = {}) {
  const query = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value));
  });
  const url = crmApiUrl(`/api/crm/opportunities/solution-products/export${query.toString() ? `?${query.toString()}` : ''}`);
  const response = await apiFetchRaw(url, {
    method: 'GET',
  }, null, { timeoutMs: 60000 });
  const blob = await response.blob();
  const filename = responseFilename(response, '方案产品导出.xlsx');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  URL.revokeObjectURL(link.href);
  link.remove();
  return filename;
}

export async function exportOpportunities(params = {}) {
  const query = new URLSearchParams();
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value));
  });
  const url = crmApiUrl(`/api/crm/opportunities/export${query.toString() ? `?${query.toString()}` : ''}`);
  const response = await apiFetchRaw(url, {
    method: 'GET',
  }, null, { timeoutMs: 60000 });
  const blob = await response.blob();
  const filename = responseFilename(response, '商机列表导出.xlsx');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  URL.revokeObjectURL(link.href);
  link.remove();
  return filename;
}

export async function loadProcurementAnnouncements(params = {}) {
  const data = await apiGet('/api/crm/procurement-announcements', params, { timeoutMs: 45000 });
  return {
    items: Array.isArray(data.items) ? data.items : [],
    total: Number(data.total || 0),
    offset: Number(data.offset || 0),
    limit: Number(data.limit || 0),
    statusCounts: data.statusCounts || {},
    typeStatusCounts: data.typeStatusCounts || {},
    filterOptions: data.filterOptions || {},
  };
}

export async function loadProcurementSettings() {
  const response = await apiGet('/api/crm/procurement-settings');
  return response?.data && typeof response.data === 'object' ? response.data : response;
}

export async function saveProcurementSettings(payload) {
  const response = await apiPut('/api/crm/procurement-settings', payload);
  return response?.data && typeof response.data === 'object' ? response.data : response;
}

export async function loadProcurementRuleUsers() {
  const data = await apiGet('/api/crm/procurement-rule-users');
  return Array.isArray(data.items) ? data.items : [];
}

export async function loadProcurementUserRule(userId = '') {
  const response = await apiGet('/api/crm/procurement-user-rule', userId ? { userId } : {});
  return response?.data && typeof response.data === 'object' ? response.data : response;
}

export async function saveProcurementUserRule(payload) {
  const response = await apiPut('/api/crm/procurement-user-rule', payload);
  return response?.data && typeof response.data === 'object' ? response.data : response;
}

export async function replayProcurementRules(payload) {
  const response = await apiPost('/api/crm/procurement-rule-replay', payload, { timeoutMs: 120000 });
  return response?.data && typeof response.data === 'object' ? response.data : response;
}

export async function loadProcurementAnnouncement(announcementId) {
  const data = await apiGet(`/api/crm/procurement-announcements/${encodeURIComponent(announcementId)}`);
  return data.item || null;
}

export async function saveProcurementAnnouncementStatus(announcementId, processStatus, extra = {}) {
  const data = await apiPost(`/api/crm/procurement-announcements/${encodeURIComponent(announcementId)}`, {
    processStatus,
    ...extra,
  }, { timeoutMs: 45000 });
  return data.item || null;
}

export async function loadCrmProducts(params = {}) {
  const data = await apiGet('/api/crm/products', params);
  return {
    items: Array.isArray(data.items) ? data.items : [],
    total: Number(data.total || 0),
    page: Number(data.page || params.page || 1),
    pageSize: Number(data.pageSize || params.pageSize || 20),
    categoriesA: Array.isArray(data.categoriesA) ? data.categoriesA : [],
    categoriesB: Array.isArray(data.categoriesB) ? data.categoriesB : [],
    productDomains: Array.isArray(data.productDomains) ? data.productDomains : [],
  };
}

const SOLUTION_PRODUCT_STATS_CACHE_TTL_MS = 5 * 60 * 1000;

function normalizeSolutionProductStats(data) {
  return {
    items: Array.isArray(data.items) ? data.items : [],
    total: Number(data.total || data.items?.length || 0),
    summary: data.summary || {},
  };
}

export async function loadSolutionProductStats(params = {}, options = {}) {
  const cacheable = !String(params.productKey || '').trim();
  const loader = () => apiGet(
    '/api/crm/opportunities/solution-products/stats',
    params,
    { timeoutMs: 45000 },
  ).then(normalizeSolutionProductStats);
  if (!cacheable) return loader();

  const cacheKey = crmCacheKey('solution-product-stats', params);
  if (options.force === true) crmMemoryCache.delete(cacheKey);
  return getCachedCrmRequest(cacheKey, SOLUTION_PRODUCT_STATS_CACHE_TTL_MS, loader);
}

export async function saveOpportunity(opportunity, { integrators = null, competitors = null } = {}) {
  const payload = { ...opportunity };
  if (integrators) payload.integrators = integrators;
  if (competitors) payload.competitors = competitors;
  const path = opportunity?.id ? `/api/crm/opportunities/${encodeURIComponent(opportunity.id)}` : '/api/crm/opportunities';
  const data = await apiPost(path, payload);
  return data;
}

export function loadOpportunityQuickCards(params) {
  return apiGet('/api/crm/opportunity-quick-cards', params);
}

export function updateOpportunityQuickCards(payload) {
  return apiPut('/api/crm/opportunity-quick-cards', payload);
}

export function loadOpportunityDuplicateReviews(params) {
  return apiGet('/api/crm/opportunity-duplicates', params);
}

export function updateOpportunityDuplicateReview(payload) {
  return apiPut('/api/crm/opportunity-duplicates', payload);
}

export function saveHistoricalContract(payload) {
  return apiPost('/api/crm/workbench-historical-contracts', payload);
}

export function loadHistoricalContracts(params) {
  return apiGet('/api/crm/workbench-historical-contracts', params);
}

export function saveHistoricalContractDraft(payload) {
  return apiPut('/api/crm/workbench-historical-contracts', payload);
}

export function previewWorkbenchContract(payload, endpoint) {
  return apiPost(endpoint, { ...payload, format: 'preview' }, { timeoutMs: 60000 });
}

export async function exportWorkbenchContract(payload, format, endpoint) {
  const response = await apiFetchRaw(endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...payload, format }),
  }, null, { timeoutMs: 60000 });
  return { blob: await response.blob(), filename: responseFilename(response, `销售合同.${format}`) };
}

export function loadWorkbenchActivities() {
  return apiGet('/api/crm/workbench-activities');
}

export async function saveWorkbenchActivity(payload, files = []) {
  if (!files.length) return apiPut('/api/crm/workbench-activities', payload);
  const body = new FormData();
  body.append('payload', JSON.stringify(payload));
  files.forEach(file => body.append('files', file));
  const response = await apiFetchRaw('/api/crm/workbench-activities', { method: 'POST', body }, null, { timeoutMs: 60000 });
  return response.json();
}

export async function downloadWorkbenchActivityFile(activityId, attachmentId) {
  const result = await apiFetchRaw(`/api/crm/workbench-activities/${encodeURIComponent(activityId)}/attachments/${encodeURIComponent(attachmentId)}`);
  return result.blob();
}

export async function reviewOpportunityContract(opportunityId, payload = {}) {
  const data = await apiPost(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}/contract-review`, payload);
  return data.item;
}

export async function loadOpportunityOtherBusiness(year, businessType = 'other') {
  return apiGet('/api/crm/opportunities/other-business', { year, businessType });
}

export async function saveOpportunityOtherBusinessContributor({
  businessType = 'other',
  year,
  contributorUserId,
  monthlyAmounts,
  contributorRevision = '0',
}) {
  return apiPost('/api/crm/opportunities/other-business', {
    action: 'save_contributor',
    businessType,
    year,
    contributorUserId,
    monthlyAmounts: monthlyAmounts || {},
    contributorRevision: String(contributorRevision || '0'),
  });
}

export async function saveOpportunityOtherBusinessAttachment({ businessType = 'other', year, revision = '0', attachment }) {
  const formData = new FormData();
  formData.append('action', 'save_attachment');
  formData.append('businessType', businessType);
  formData.append('year', String(year));
  formData.append('revision', String(revision || '0'));
  if (attachment) formData.append('attachment', attachment);
  const response = await apiFetchRaw('/api/crm/opportunities/other-business', {
    method: 'POST',
    body: formData,
  }, null, { timeoutMs: 60000 });
  return parseJsonSafely(response);
}

export async function downloadOpportunityOtherBusinessAttachment(year, businessType = 'other') {
  const query = new URLSearchParams({ businessType });
  const response = await apiFetchRaw(`/api/crm/opportunities/other-business/${encodeURIComponent(year)}/attachment?${query.toString()}`, {}, null, { timeoutMs: 60000 });
  return {
    blob: await response.blob(),
    filename: responseFilename(response, '其他业务附件'),
  };
}

export async function uploadOpportunityContractAttachments(files, { opportunityId = '', historicalRequestId = '' } = {}) {
  const formData = new FormData();
  Array.from(files || []).forEach(file => {
    formData.append('files', file);
  });
  if (opportunityId) formData.append('opportunityId', opportunityId);
  if (historicalRequestId) formData.append('historicalRequestId', historicalRequestId);
  const response = await apiFetchRaw('/api/crm/opportunities/contract-attachments/upload', {
    method: 'POST',
    body: formData,
  }, null, { timeoutMs: 60000 });
  const data = await parseJsonSafely(response);
  return Array.isArray(data.items) ? data.items : [];
}

export async function downloadOpportunityContractAttachment(opportunityId, attachmentId) {
  const response = await apiFetchRaw(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}/contract-attachments/${encodeURIComponent(attachmentId)}`, {}, null, { timeoutMs: 60000 });
  return {
    blob: await response.blob(),
    filename: responseFilename(response, '合同文件'),
  };
}

export async function downloadHistoricalContractAttachment(requestId, attachmentId) {
  const response = await apiFetchRaw(`/api/crm/workbench-historical-contracts/${encodeURIComponent(requestId)}/attachments/${encodeURIComponent(attachmentId)}`, {}, null, { timeoutMs: 60000 });
  return {
    blob: await response.blob(),
    filename: responseFilename(response, '合同文件'),
  };
}

export async function downloadWorkbenchContractAttachment(contractId, attachmentId) {
  const response = await apiFetchRaw(`/api/crm/workbench-contracts/${encodeURIComponent(contractId)}/attachments/${encodeURIComponent(attachmentId)}`, {}, null, { timeoutMs: 60000 });
  return { blob: await response.blob(), filename: responseFilename(response, '合同文件') };
}

export async function previewOpportunityContractPdf(opportunityId, payload) {
  const response = await apiPost(
    `/api/crm/opportunities/${encodeURIComponent(opportunityId)}/contract-pdf-preview`,
    payload || {},
    { timeoutMs: 60000 },
  );
  return {
    previewUrl: String(response.previewUrl || ''),
    filename: String(response.filename || '销售合同预览.pdf'),
    expiresIn: Number(response.expiresIn || 0),
  };
}

export async function deleteOpportunity(opportunityId) {
  return apiDelete(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}`);
}

export async function loadDeletedOpportunities(params = {}) {
  const data = await apiGet('/api/crm/opportunities', { ...params, onlyDeleted: 1 });
  return {
    items: Array.isArray(data.items) ? data.items : [],
    opportunityIntegrators: Array.isArray(data.opportunityIntegrators) ? data.opportunityIntegrators : [],
    opportunityCompetitors: Array.isArray(data.opportunityCompetitors) ? data.opportunityCompetitors : [],
  };
}

export async function restoreOpportunity(opportunityId) {
  const data = await apiPost(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}`, { restore: true });
  return data;
}

export async function saveOpportunityStage(opportunityId, stage, stageDesc = undefined) {
  const payload = { stage };
  if (stageDesc !== undefined) payload.stageDesc = stageDesc;
  const data = await apiPost(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}/stage`, payload);
  return data.item;
}

export async function saveOpportunityStar(opportunityId, starred) {
  const data = await apiPost(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}/star`, { starred });
  return data.item;
}

export async function loadCrmHistory(module, targetId) {
  const data = await apiGet(`/api/crm/history/${encodeURIComponent(module)}/${encodeURIComponent(targetId)}`);
  return Array.isArray(data.items) ? data.items : [];
}
