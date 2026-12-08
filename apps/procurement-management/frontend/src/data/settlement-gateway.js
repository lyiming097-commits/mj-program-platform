import { apiGet, apiPost, apiPut, apiUpload } from '@/api';
import { API } from './server/common.js';

const operationId = () => crypto.randomUUID();
const command = (body, version) => ({ ...body, operationId: body?.operationId || operationId(), ...(version == null ? {} : { expectedVersion: Number(version) }) });

async function page(path, params = {}) {
  const rows = [];
  let pageNo = 1;
  do {
    const result = await apiGet(`${API}/${path}`, { ...params, page: pageNo, pageSize: 100 });
    rows.push(...(result.items || []));
    if (pageNo >= Number(result.totalPages || 1)) break;
    pageNo += 1;
  } while (pageNo < 1000);
  return rows;
}

export function createSettlementGateway() {
  return {
    operationId,
    overview: (ledgerId) => apiGet(`${API}/settlement/overview`, ledgerId ? { ledgerId } : null),
    purchases: (ledgerId) => page('settlement/purchases', ledgerId ? { ledgerId } : {}),
    purchaseDetail: (id) => apiGet(`${API}/settlement/purchases/${id}`),
    draftDetail: (id) => apiGet(`${API}/settlement/drafts/${id}`),
    requestDetail: (id) => apiGet(`${API}/settlement/requests/${id}`),
    invoiceDetail: (id) => apiGet(`${API}/settlement/invoices/${id}`),
    expenseDetail: (id) => apiGet(`${API}/settlement/expenses/${id}`),
    expenses: (ledgerId) => page('settlement/expenses', ledgerId ? { ledgerId } : {}),
    invoices: (ledgerId) => page('settlement/invoices', ledgerId ? { ledgerId } : {}),
    requests: (ledgerId, queue = '') => page('settlement/requests', { ...(ledgerId ? { ledgerId } : {}), ...(queue ? { queue } : {}) }),
    drafts: (ledgerId) => page('settlement/drafts', ledgerId ? { ledgerId } : {}),
    createExpense: (body) => apiPost(`${API}/settlement/expenses`, command(body)),
    updateExpense: (id, body, version) => apiPut(`${API}/settlement/expenses/${id}`, command(body, version)),
    voidExpense: (id, reason, version, operationId) => apiPost(`${API}/settlement/expenses/${id}/void`, command({ reason, operationId }, version)),
    allocateExpense: (id, body, version) => apiPost(`${API}/settlement/expenses/${id}/allocations`, command(body, version)),
    reviewExpenseInvoiceLater: (id, body, version) => apiPost(`${API}/settlement/expenses/${id}/invoice-later-review`, command(body, version)),
    associateExpenseInvoices: (id, body, version) => apiPost(`${API}/settlement/expenses/${id}/invoices`, command(body, version)),
    createInvoice: (body) => apiPost(`${API}/settlement/invoices`, command(body)),
    updateInvoice: (id, body, version) => apiPut(`${API}/settlement/invoices/${id}`, command(body, version)),
    voidInvoice: (id, reason, version, operationId) => apiPost(`${API}/settlement/invoices/${id}/void`, command({ reason, operationId }, version)),
    allocateInvoice: (id, body, version) => apiPost(`${API}/settlement/invoices/${id}/allocations`, command(body, version)),
    reviewInvoice: (id, body, version) => apiPost(`${API}/settlement/invoices/${id}/review`, command(body, version)),
    createRequest: (body) => apiPost(`${API}/settlement/requests`, command(body)),
    createRequestBatch: (body) => apiPost(`${API}/settlement/requests/batch`, command(body)),
    provideInvoices: (id, body, version) => apiPost(`${API}/settlement/requests/${id}/invoices`, command(body, version)),
    createDraft: (body) => apiPost(`${API}/settlement/drafts`, command(body)),
    updateDraft: (id, body, version) => apiPut(`${API}/settlement/drafts/${id}`, command(body, version)),
    draftAction: (id, action, reason = '', version) => apiPost(`${API}/settlement/drafts/${id}/action`, command({ action, reason }, version)),
    transitionRequest: (id, action, reason = '', version, operationId) => apiPost(`${API}/settlement/requests/${id}/transition`, command({ action, reason, operationId }, version)),
    registerTransaction: (id, body, version) => apiPost(`${API}/settlement/requests/${id}/transactions`, command(body, version)),
    correctTransaction: (id, body, version) => apiPost(`${API}/settlement/transactions/${id}/correct`, command(body, version)),
    addAdjustment: (body) => apiPost(`${API}/settlement/adjustments`, command(body)),
    recordRedInvoice: (id, body, version) => apiPost(`${API}/settlement/adjustments/${id}/red-invoice`, command(body, version)),
    receiveRefund: (body) => apiPost(`${API}/settlement/refunds`, command(body)),
    savePolicy: (id, body, version) => apiPut(`${API}/settlement/purchases/${id}/policy`, command(body, version)),
    createBatch: (body) => apiPost(`${API}/settlement/batches`, command(body)),
    uploadOriginal: (objectType, objectId, file, expectedVersion = 1) => {
      const form = new FormData();
      form.append('objectType', objectType);
      form.append('objectId', objectId);
      form.append('expectedVersion', String(expectedVersion));
      form.append('file', file, file.name);
      return apiUpload(`${API}/attachments/`, form);
    },
    attachments: (objectType, objectId) => page('attachments', { objectType, objectId }),
  };
}
