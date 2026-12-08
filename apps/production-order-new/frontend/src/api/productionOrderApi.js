import { apiDelete, apiGet, apiPatch, apiPost, apiPut, apiUpload } from "@/api";

function query(path, params = {}) {
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "")
      search.set(key, value);
  });
  return `${path}${search.size ? `?${search}` : ""}`;
}

const base = "/api/production-order-new";

export const productionOrderApi = {
  dashboard: (params) => apiGet(query(`${base}/dashboard`, params)),
  crmContracts: (params) => apiGet(query(`${base}/crm-contracts`, params)),
  crmCustomers: (params) => apiGet(query(`${base}/crm-customers`, params)),
  crmCustomer: (customerId) => apiGet(`${base}/crm-customers/${encodeURIComponent(customerId)}`),
  updateCrmCustomer: (customerId, payload) =>
    apiPost(`${base}/crm-customers/${encodeURIComponent(customerId)}`, payload),
  crmCompanyEntities: () => apiGet(`${base}/crm-company-entities`),
  crmCompanyEntity: (entityId) =>
    apiGet(`${base}/crm-company-entities/${encodeURIComponent(entityId)}`),
  createCrmCompanyEntity: (payload) =>
    apiPost(`${base}/crm-company-entities`, payload),
  updateCrmCompanyEntity: (entityId, payload) =>
    apiPut(`${base}/crm-company-entities/${encodeURIComponent(entityId)}`, payload),
  deleteCrmCompanyEntity: (entityId) =>
    apiDelete(`${base}/crm-company-entities/${encodeURIComponent(entityId)}`),
  crmContract: (contractId) =>
    apiGet(`${base}/crm-contracts/${encodeURIComponent(contractId)}`),
  reviewCrmContract: (contractId, payload) =>
    apiPost(`${base}/crm-contracts/${encodeURIComponent(contractId)}/review`, payload),
  crmContractPreviewUrl: (contractId, { download = false } = {}) =>
    `${base}/crm-contracts/${encodeURIComponent(contractId)}/preview${download ? "?download=1" : ""}`,
  crmContractAttachmentUrl: (contractId, attachmentId, { download = false } = {}) =>
    `${base}/crm-contracts/${encodeURIComponent(contractId)}/attachments/${encodeURIComponent(attachmentId)}${download ? "?download=1" : ""}`,
  crmOpportunitiesView: (params) => apiGet(query(`${base}/crm-opportunities`, params)),
  orders: (params) => apiGet(query(`${base}/orders`, params)),
  order: (orderNo, params) =>
    apiGet(query(`${base}/orders/${encodeURIComponent(orderNo)}`, params)),
  createOrder: (payload) => apiPost(`${base}/orders`, payload),
  crmOpportunities: (params) => apiGet(query(`${base}/crm-project-opportunities`, params)),
  crmOpportunity: (opportunityId) =>
    apiGet(`${base}/crm-project-opportunities/${encodeURIComponent(opportunityId)}`),
  crmOpportunitySolutionProducts: (opportunityId) =>
    apiGet(`${base}/crm-project-opportunities/${encodeURIComponent(opportunityId)}/solution-products`),
  crmOpportunityContracts: (opportunityId) =>
    apiGet(`${base}/crm-project-opportunities/${encodeURIComponent(opportunityId)}/contracts`),
  crmOpportunityControl: (opportunityId) =>
    apiGet(`${base}/crm-opportunity-controls/${encodeURIComponent(opportunityId)}`),
  productCatalog: (params) => apiGet(query(`${base}/product-catalog`, params)),
  productBoms: (params) => apiGet(query(`${base}/product-catalog/boms`, params)),
  lockCrmOpportunity: (opportunityId, payload = {}) =>
    apiPost(`${base}/crm-opportunity-controls/${encodeURIComponent(opportunityId)}/lock`, payload),
  unlockCrmOpportunity: (opportunityId, payload = {}) =>
    apiPost(`${base}/crm-opportunity-controls/${encodeURIComponent(opportunityId)}/unlock`, payload),
  updateOrder: (orderNo, payload) =>
    apiPatch(`${base}/orders/${encodeURIComponent(orderNo)}`, payload),
  deleteOrder: (orderNo) =>
    apiDelete(`${base}/orders/${encodeURIComponent(orderNo)}`),
  restoreOrder: (orderNo) =>
    apiPost(`${base}/orders/${encodeURIComponent(orderNo)}`, { restore: true }),
  acceptOrder: (orderNo, payload = {}) =>
    apiPost(`${base}/orders/${encodeURIComponent(orderNo)}/accept`, payload),
  archiveOrder: (orderNo, payload = {}) =>
    apiPost(`${base}/orders/${encodeURIComponent(orderNo)}/archive`, payload),
  addOrderRecord: (orderNo, payload) =>
    apiPost(`${base}/orders/${encodeURIComponent(orderNo)}/records`, payload),
  updateStagePlan: (orderNo, payload) =>
    apiPut(`${base}/orders/${encodeURIComponent(orderNo)}/stage-plan`, payload),
  transitionProduct: (orderNo, productNo, payload) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/products/${encodeURIComponent(productNo)}/transition`,
      payload,
    ),
  updateProduct: (orderNo, productNo, payload) =>
    apiPatch(
      `${base}/orders/${encodeURIComponent(orderNo)}/products/${encodeURIComponent(productNo)}`,
      payload,
    ),
  replaceSplits: (orderNo, productNo, items) =>
    apiPut(
      `${base}/orders/${encodeURIComponent(orderNo)}/products/${encodeURIComponent(productNo)}/splits`,
      { items },
    ),
  setSplitMode: (orderNo, productNo, mode) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/products/${encodeURIComponent(productNo)}/split-mode`,
      { mode },
    ),
  saveContract: (orderNo, payload) =>
    apiPut(`${base}/orders/${encodeURIComponent(orderNo)}/contract`, payload),
  submitContract: (orderNo, payload = {}) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/contract/submit`,
      payload,
    ),
  contractRiskCheck: (orderNo) =>
    apiGet(`${base}/orders/${encodeURIComponent(orderNo)}/contract/risk-check`),
  cancelContractSubmit: (orderNo, payload = {}) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/contract/cancel-submit`,
      payload,
    ),
  returnContractStage: (orderNo, stageId, payload) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/contract/stages/${encodeURIComponent(stageId)}/return`,
      payload,
    ),
  signContract: (orderNo, payload) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/contract/sign`,
      payload,
    ),
  voidContract: (orderNo, payload) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/contract/void`,
      payload,
    ),
  submitPreorder: (orderNo, payload) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/preorder/submit`,
      payload,
    ),
  voidPreorder: (orderNo, payload) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/preorder/void`,
      payload,
    ),
  decideApproval: (taskId, payload) =>
    apiPost(`${base}/contract-approval/tasks/${taskId}`, payload),
  approvalDirectory: () => apiGet(`${base}/contract-approval/directory`),
  businessRoles: () => apiGet(`${base}/business-roles`),
  updateBusinessRoles: (payload) => apiPut(
    `${base}/business-roles`,
    Array.isArray(payload) ? { items: payload } : payload,
  ),
  addApprovalLevel: (reviewId, payload) =>
    apiPost(`${base}/contract-reviews/${reviewId}/levels`, payload),
  shipmentOrders: (params) =>
    apiGet(query(`${base}/shipment-orders`, params)),
  shipments: (params) => apiGet(query(`${base}/shipments`, params)),
  shipmentDetail: (shipmentNo) =>
    apiGet(`${base}/shipments/${encodeURIComponent(shipmentNo)}`),
  createShipment: (payload) => apiPost(`${base}/shipments`, payload),
  updateShipment: (shipmentNo, payload) =>
    apiPut(`${base}/shipments/${encodeURIComponent(shipmentNo)}`, payload),
  voidShipment: (shipmentNo) =>
    apiDelete(`${base}/shipments/${encodeURIComponent(shipmentNo)}`),
  uploadShipmentAttachments: ({ shipmentNo, files }) => {
    const form = new FormData();
    Array.from(files || []).forEach((file) => form.append("files", file));
    return apiUpload(
      `${base}/shipments/${encodeURIComponent(shipmentNo)}/attachments`,
      form,
    );
  },
  deleteShipmentAttachment: (shipmentNo, attachmentId) =>
    apiDelete(
      `${base}/shipments/${encodeURIComponent(shipmentNo)}/attachments/${encodeURIComponent(attachmentId)}`,
    ),
  shipmentAttachmentUrl: (shipmentNo, attachmentId) =>
    `${base}/shipments/${encodeURIComponent(shipmentNo)}/attachments/${encodeURIComponent(attachmentId)}`,
  updateNonOrderShipment: (shipmentNo, payload) =>
    apiPatch(`${base}/shipments/${encodeURIComponent(shipmentNo)}`, payload),
  confirmArrival: (shipmentNo, payload) =>
    apiPost(
      `${base}/shipments/${encodeURIComponent(shipmentNo)}/arrival`,
      payload,
    ),
  closeShipment: (shipmentNo) =>
    apiPost(`${base}/shipments/${encodeURIComponent(shipmentNo)}/close`, {}),
  financeTasks: (kind, params) =>
    apiGet(query(`${base}/finance/${kind}/tasks`, params)),
  createFinanceTask: (kind, payload) =>
    apiPost(`${base}/finance/${kind}/tasks`, payload),
  advanceFinanceTask: (taskNo, action, payload = {}) =>
    apiPost(
      `${base}/finance/tasks/${encodeURIComponent(taskNo)}/${action}`,
      payload,
    ),
  updateFinanceTask: (taskNo, payload) =>
    apiPatch(`${base}/finance/tasks/${encodeURIComponent(taskNo)}`, payload),
  voidFinanceTask: (taskNo, payload = {}) =>
    apiDelete(`${base}/finance/tasks/${encodeURIComponent(taskNo)}`, { body: payload }),
  receipts: (params) => apiGet(query(`${base}/payment-receipts`, params)),
  createReceipt: (payload) => apiPost(`${base}/payment-receipts`, payload),
  updateReceipt: (receiptNo, payload) =>
    apiPatch(`${base}/payment-receipts/${encodeURIComponent(receiptNo)}`, payload),
  deleteReceipt: (receiptNo) =>
    apiDelete(`${base}/payment-receipts/${encodeURIComponent(receiptNo)}`),
  allocateReceipt: (receiptNo, allocations) =>
    apiPost(
      `${base}/payment-receipts/${encodeURIComponent(receiptNo)}/allocate`,
      { allocations },
    ),
  refundPayment: (allocationId, payload) =>
    apiPost(`${base}/payment-allocations/${allocationId}/refund`, payload),
  uploadFinanceAttachment: ({ ownerType, ownerId, file }) => {
    const form = new FormData();
    form.append("ownerType", ownerType);
    form.append("ownerId", ownerId);
    form.append("file", file);
    return apiUpload(`${base}/finance-attachments`, form);
  },
  deleteFinanceAttachment: (attachmentId) =>
    apiDelete(`${base}/finance-attachments/${encodeURIComponent(attachmentId)}`),
  financeAttachmentUrl: (attachmentId) =>
    `${base}/finance-attachments/${encodeURIComponent(attachmentId)}`,
  expenses: (params) => apiGet(query(`${base}/expenses`, params)),
  createExpense: (payload) => apiPost(`${base}/expenses`, payload),
  updateExpense: (expenseNo, payload) =>
    apiPatch(`${base}/expenses/${encodeURIComponent(expenseNo)}`, payload),
  deleteExpense: (expenseNo) =>
    apiDelete(`${base}/expenses/${encodeURIComponent(expenseNo)}`),
  allocateExpense: (expenseNo, allocations) =>
    apiPost(`${base}/expenses/${encodeURIComponent(expenseNo)}/allocate`, {
      allocations,
    }),
  registerOrderExpense: (orderNo, payload) =>
    apiPost(`${base}/orders/${encodeURIComponent(orderNo)}/expenses`, payload),
  confirmOrderExpenses: (orderNo, payload = {}) =>
    apiPost(
      `${base}/orders/${encodeURIComponent(orderNo)}/expenses/confirm`,
      payload,
    ),
  bonuses: (params) => apiGet(query(`${base}/bonuses`, params)),
  simulateBonus: (payload) => apiPost(`${base}/bonuses/simulate`, payload),
  createBonusSettlement: (payload) => apiPost(`${base}/bonuses`, payload),
  payBonusSettlement: (settlementNo, payload) =>
    apiPost(`${base}/bonuses/${encodeURIComponent(settlementNo)}/pay`, payload),
  urgeTasks: (params) => apiGet(query(`${base}/urge-tasks`, params)),
  createUrge: (payload) => apiPost(`${base}/urge-tasks`, payload),
  completeUrge: (ticketNo, payload = {}) =>
    apiPost(
      `${base}/urge-tasks/${encodeURIComponent(ticketNo)}/complete`,
      payload,
    ),
  workshopTasks: (params) => apiGet(query(`${base}/workshop-tasks`, params)),
  createWorkshopTask: (payload) => apiPost(`${base}/workshop-tasks`, payload),
  workshopAction: (taskNo, action, payload = {}) =>
    apiPost(
      `${base}/workshop-tasks/${encodeURIComponent(taskNo)}/${action}`,
      payload,
    ),
  reorderWorkshop: (workshop, taskNumbers) =>
    apiPut(`${base}/workshop-tasks/reorder/${workshop}`, { taskNumbers }),
  workshopResources: (params) =>
    apiGet(query(`${base}/workshop-resources`, params)),
  createWorkshopResource: (payload) =>
    apiPost(`${base}/workshop-resources`, payload),
  updateWorkshopResource: (resourceNo, payload) =>
    apiPatch(`${base}/workshop-resources`, { ...payload, resourceNo }),
  activateWorkshopResource: (resourceNo) =>
    apiPost(`${base}/workshop-resources/${encodeURIComponent(resourceNo)}/activate`, {}),
  deactivateWorkshopResource: (resourceNo) =>
    apiPost(`${base}/workshop-resources/${encodeURIComponent(resourceNo)}/deactivate`, {}),
  deleteWorkshopResource: (resourceNo) =>
    apiDelete(`${base}/workshop-resources/${encodeURIComponent(resourceNo)}/delete`),
  restoreWorkshopResource: (resourceNo) =>
    apiPost(`${base}/workshop-resources/${encodeURIComponent(resourceNo)}/restore`, {}),
  reserveWorkshop: (taskNo, payload) =>
    apiPost(
      `${base}/workshop-tasks/${encodeURIComponent(taskNo)}/reservations`,
      payload,
    ),
  releaseWorkshopReservation: (reservationId) =>
    apiPost(`${base}/workshop-reservations/${reservationId}/release`, {}),
  workshopFaults: (params) => apiGet(query(`${base}/workshop-faults`, params)),
  createWorkshopFault: (payload) => apiPost(`${base}/workshop-faults`, payload),
  recoverWorkshopFault: (faultId, payload = {}) =>
    apiPost(`${base}/workshop-faults/${faultId}/recover`, payload),
  customerRelations: (params) =>
    apiGet(query(`${base}/customer-relations`, params)),
  settings: (params) => apiGet(query(`${base}/business-settings`, params)),
  updateSetting: (key, value) =>
    apiPut(`${base}/business-settings/${encodeURIComponent(key)}`, { value }),
};
