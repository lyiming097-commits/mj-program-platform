import { apiDelete, apiGet, apiPost } from '@/api';
import { customers, customerContacts, opportunities } from './mock-data_phone.js';

const crmResourceRevisions = new Map();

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
  const nextCustomers = Array.isArray(state.customers) ? state.customers : [];
  const nextDealerCustomers = Array.isArray(state.dealerCustomers) ? state.dealerCustomers : [];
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
  const nextCustomers = Array.isArray(data.items) ? data.items : [];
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
  return Array.isArray(data.items) ? data.items : [];
}

export { loadRegionDirectory as loadCrmRegions } from './region-directory.js';

export async function loadCrmDealers(params = {}) {
  const data = await apiGet('/api/crm/dealers', params);
  return Array.isArray(data.items) ? data.items : [];
}

export async function loadCurrentCrmPermission() {
  return apiGet('/api/crm/permissions/current');
}

export async function loadCrmPermissions() {
  const data = await apiGet('/api/crm/permissions');
  crmResourceRevisions.set('permissions', data.revision || '');
  return data;
}

export async function loadCrmPermissionDirectory(params = {}) {
  const data = await apiGet('/api/crm/permissions/directory', params);
  crmResourceRevisions.set('auth-org', String(data.orgRevision ?? ''));
  return data;
}

export async function loadCrmEmployeeDirectory() {
  return apiGet('/api/crm/directory/employees');
}

export async function loadCrmSalesOrgSettings() {
  const data = await apiGet('/api/crm/sales-org');
  crmResourceRevisions.set('sales-org', data.salesOrgRevision || '');
  return data;
}

export async function saveCrmPermissions(items) {
  const data = await apiPost('/api/crm/permissions', {
    items,
    revision: crmResourceRevisions.get('permissions') || '',
    orgRevision: crmResourceRevisions.get('auth-org') || '',
  });
  crmResourceRevisions.set('permissions', data.revision || '');
  return data;
}

export async function saveCrmSalesOrgSettings(salesOrgSettings) {
  const data = await apiPost('/api/crm/sales-org', {
    salesOrgSettings,
    revision: crmResourceRevisions.get('sales-org') || '',
    orgRevision: crmResourceRevisions.get('auth-org') || '',
  });
  crmResourceRevisions.set('sales-org', data.salesOrgRevision || '');
  return data;
}

export async function saveCustomer(customer) {
  const path = customer?.id && !customer?.isNew ? `/api/crm/customers/${encodeURIComponent(customer.id)}` : '/api/crm/customers';
  const data = await apiPost(path, customer);
  return data.item;
}

export async function loadCustomer(customerId) {
  const data = await apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}`);
  const item = data.item;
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

export async function transferCustomers({ customerIds, ownerUserId, owner, department, departmentId }) {
  const data = await apiPost('/api/crm/customers/bulk-transfer', {
    customerIds,
    ownerUserId,
    owner,
    department,
    departmentId,
  });
  return data;
}

export async function deleteCustomer(customerId) {
  return apiDelete(`/api/crm/customers/${encodeURIComponent(customerId)}`);
}

export async function loadDeletedCustomers() {
  const data = await apiGet('/api/crm/customers?onlyDeleted=1');
  return Array.isArray(data.items) ? data.items : [];
}

export async function restoreCustomer(customerId) {
  const data = await apiPost(`/api/crm/customers/${encodeURIComponent(customerId)}`, { restore: true });
  return data.item;
}

export async function loadCustomerContacts(customerId) {
  const data = await apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`);
  crmResourceRevisions.set(`customer-contacts:${customerId}`, data.revision || '');
  customerContacts.set(customerId, data.items || []);
  return data.items || [];
}

export async function saveCustomerContacts(customerId, contacts, options = {}) {
  const revisionKey = `customer-contacts:${customerId}`;
  if (!crmResourceRevisions.get(revisionKey)) {
    const current = await apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`);
    crmResourceRevisions.set(revisionKey, current.revision || '');
  }
  const body = { items: contacts, revision: crmResourceRevisions.get(revisionKey) || '' };
  if (Array.isArray(options.deleteIds)) {
    body.deleteIds = options.deleteIds;
  }
  const data = await apiPost(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`, body);
  crmResourceRevisions.set(revisionKey, data.revision || '');
  customerContacts.set(customerId, data.items || []);
  return data.items || [];
}

export async function saveVisit(visit) {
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
  return Array.isArray(data.items) ? data.items : [];
}

export async function loadWorkLogMonthSummary({ employeeUserId, year, month, reportedToMe = false } = {}) {
  const data = await apiGet('/api/crm/work-logs', {
    ...(reportedToMe ? { reportedToMe: 1 } : { employeeUserId }),
    year,
    month,
    statusOnly: 1,
  });
  return {
    items: Array.isArray(data.items) ? data.items : [],
    employeeUserId: String(data.employeeUserId || employeeUserId || ''),
    year: Number(data.year || year || 0),
    month: Number(data.month || month || 0),
    reportedToMe: Boolean(data.reportedToMe ?? reportedToMe),
    reportedToMeCount: Math.max(0, Number(data.reportedToMeCount || 0)),
  };
}

export async function loadVisitStats(params = {}) {
  const data = await apiGet('/api/crm/visits', { ...params, statsOnly: 1 });
  return {
    items: Array.isArray(data.items) ? data.items : [],
    visitStatsEmployees: Array.isArray(data.visitStatsEmployees) ? data.visitStatsEmployees : [],
  };
}

export async function loadOpportunities(params = {}) {
  const data = await apiGet('/api/crm/opportunities', params);
  const nextOpportunities = Array.isArray(data.items) ? data.items : [];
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
  };
}

export async function loadOpportunity(opportunityId) {
  return apiGet(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}`);
}

export async function saveOpportunity(opportunity, { integrators = null, competitors = null } = {}) {
  const payload = { ...opportunity };
  if (integrators) payload.integrators = integrators;
  if (competitors) payload.competitors = competitors;
  const path = opportunity?.id ? `/api/crm/opportunities/${encodeURIComponent(opportunity.id)}` : '/api/crm/opportunities';
  const data = await apiPost(path, payload);
  return data;
}

export async function deleteOpportunity(opportunityId) {
  return apiDelete(`/api/crm/opportunities/${encodeURIComponent(opportunityId)}`);
}

export async function loadDeletedOpportunities() {
  const data = await apiGet('/api/crm/opportunities?onlyDeleted=1');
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
