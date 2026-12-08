import { apiDelete, apiGet, apiPost } from '@/api';
import { customers, customerContacts, opportunities } from './mock-data.js';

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
    opportunities: nextOpportunities,
    opportunityIntegrators: Array.isArray(state.opportunityIntegrators) ? state.opportunityIntegrators : [],
    opportunityCompetitors: Array.isArray(state.opportunityCompetitors) ? state.opportunityCompetitors : [],
  };
}

export async function loadCrmState() {
  const state = await apiGet('/api/crm/state');
  return applyCrmState(state);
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

export async function deleteCustomer(customerId) {
  return apiDelete(`/api/crm/customers/${encodeURIComponent(customerId)}`);
}

export async function saveCustomerContacts(customerId, contacts) {
  const revisionKey = `customer-contacts:${customerId}`;
  if (!crmResourceRevisions.get(revisionKey)) {
    const current = await apiGet(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`);
    crmResourceRevisions.set(revisionKey, current.revision || '');
  }
  const data = await apiPost(`/api/crm/customers/${encodeURIComponent(customerId)}/contacts`, {
    items: contacts,
    revision: crmResourceRevisions.get(revisionKey) || '',
  });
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

export async function saveOpportunity(opportunity, { integrators = null, competitors = null } = {}) {
  const payload = { ...opportunity };
  if (integrators) payload.integrators = integrators;
  if (competitors) payload.competitors = competitors;
  const path = opportunity?.id ? `/api/crm/opportunities/${encodeURIComponent(opportunity.id)}` : '/api/crm/opportunities';
  const data = await apiPost(path, payload);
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
