import { apiDelete, apiFetchRaw, apiGet, apiPost, apiPut } from "@/api";
import { trackPageWrite } from "@/composables/useUnsavedChangesGuard";

const PROXY_ROOT = "/api/production-order-new/crm-parity";
const CONTRACT_WORKFLOW_STAGE_KEYS = Object.freeze([
  "contract",
  "split",
  "production",
  "shipping",
  "invoice",
  "payment",
  "expense",
  "archive",
]);

function proxyPath(path) {
  const normalized = String(path || "").replace(/^\/+/, "");
  return `${PROXY_ROOT}/${normalized}`;
}

function rewriteCrmUrl(value) {
  if (typeof value !== "string") return value;
  if (value.startsWith("/api/crm/")) return proxyPath(value.slice("/api/crm/".length));
  return value;
}

function rewriteResponseUrls(value) {
  if (Array.isArray(value)) return value.map(rewriteResponseUrls);
  if (!value || typeof value !== "object") return rewriteCrmUrl(value);
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, rewriteResponseUrls(item)]));
}

async function get(path, params = {}) {
  return rewriteResponseUrls(await apiGet(proxyPath(path), params));
}

export async function loadCurrentCrmPermission(options = {}) {
  return rewriteResponseUrls(await apiGet(proxyPath("permissions/current"), null, options));
}

async function post(path, payload = {}, options = undefined) {
  return rewriteResponseUrls(await apiPost(proxyPath(path), payload, options));
}

async function put(path, payload = {}) {
  return rewriteResponseUrls(await apiPut(proxyPath(path), payload));
}

async function remove(path) {
  return rewriteResponseUrls(await apiDelete(proxyPath(path)));
}

async function parseJsonSafely(response) {
  try {
    return rewriteResponseUrls(await response.json());
  } catch {
    return {};
  }
}

function responseFilename(response, fallback = "附件") {
  const disposition = String(response.headers.get("Content-Disposition") || "");
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try { return decodeURIComponent(utf8Match[1]); } catch { return utf8Match[1]; }
  }
  return disposition.match(/filename="?([^";]+)"?/i)?.[1] || fallback;
}

function rawWrite(path, options, timeoutMs) {
  return trackPageWrite(() => apiFetchRaw(
    proxyPath(path),
    options,
    null,
    { timeoutMs },
  ));
}

export async function loadCustomers(params = {}) {
  const data = await get("customers", params);
  return {
    customers: Array.isArray(data.items) ? data.items : [],
    ids: Array.isArray(data.ids) ? data.ids : [],
    total: Number(data.total || 0),
    page: Number(data.page || params.page || 1),
    pageSize: Number(data.pageSize || params.pageSize || 0),
    summary: data.summary || null,
    filterOptions: data.filterOptions || null,
    listCacheKey: data.listCacheKey || "",
    cacheHit: Boolean(data.cacheHit),
    crmDepartments: Array.isArray(data.crmDepartments) ? data.crmDepartments : [],
    enabledCrmDepartments: Array.isArray(data.enabledCrmDepartments) ? data.enabledCrmDepartments : [],
    crmEditableOwnerNames: Array.isArray(data.crmEditableOwnerNames) ? data.crmEditableOwnerNames : [],
  };
}

export async function loadCustomer(customerId) {
  const data = await get(`customers/${encodeURIComponent(customerId)}`);
  return data.item || null;
}

export async function saveCustomer(customer) {
  const data = await post(`customers/${encodeURIComponent(customer.id)}`, customer);
  return data.item || null;
}

export async function loadCrmDealers(params = {}) {
  const data = await get("dealers", params);
  return Array.isArray(data.items) ? data.items : [];
}

export async function loadCompanyEntities() {
  const data = await get("company-entities");
  return Array.isArray(data.items) ? data.items : [];
}

export async function loadCrmEmployeeDirectory() {
  return get("directory/employees");
}

export async function loadOrderRoleDirectory() {
  return apiGet("/api/production-order-new/order-applications/directory");
}

export async function loadOpportunities(params = {}) {
  const data = await get("opportunities", params);
  const boardLite = String(params.view || "").toLowerCase() === "board";
  const detailLite = boardLite || String(params.view || "").toLowerCase() === "list-lite";
  return {
    items: (Array.isArray(data.items) ? data.items : []).map((item) => (
      detailLite ? { ...item, isBoardLite: boardLite, isDetailLite: true } : item
    )),
    opportunityIntegrators: Array.isArray(data.opportunityIntegrators) ? data.opportunityIntegrators : [],
    opportunityCompetitors: Array.isArray(data.opportunityCompetitors) ? data.opportunityCompetitors : [],
    procurementPools: data.procurementPools || {},
  };
}

export async function loadOpportunity(opportunityId) {
  const data = await get(`opportunities/${encodeURIComponent(opportunityId)}`);
  return {
    item: data.item || null,
    integrators: Array.isArray(data.integrators) ? data.integrators : [],
    competitors: Array.isArray(data.competitors) ? data.competitors : [],
  };
}

export async function loadOpportunitySolutionProducts(opportunityId) {
  return get(`opportunities/${encodeURIComponent(opportunityId)}/solution-products`);
}

export async function loadCrmProducts(params = {}) {
  const data = await get("products", params);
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

function contractItemWithCapabilities(item, capabilities) {
  return item ? { ...item, capabilities: { ...(item.capabilities || {}), ...(capabilities || {}) } } : null;
}

export async function loadCrmContracts(params = {}) {
  const data = await get("contracts", params);
  const rawWorkflowCounts = data.workflowInProgressCounts;
  const workflowInProgressCounts = (
    rawWorkflowCounts
    && typeof rawWorkflowCounts === "object"
    && !Array.isArray(rawWorkflowCounts)
    && CONTRACT_WORKFLOW_STAGE_KEYS.every((key) => Number.isFinite(Number(rawWorkflowCounts[key])))
      ? Object.fromEntries(CONTRACT_WORKFLOW_STAGE_KEYS.map((key) => [
        key,
        Math.max(0, Math.trunc(Number(rawWorkflowCounts[key]))),
      ]))
      : null
  );
  return {
    items: Array.isArray(data.items) ? data.items.map(item => contractItemWithCapabilities(item, data.capabilities)) : [],
    total: Number(data.total || 0),
    page: Number(data.page || 1),
    pageSize: Number(data.pageSize || 20),
    totalPages: Number(data.totalPages || 1),
    workflowInProgressCounts,
  };
}

export async function loadCrmContract(contractId) {
  const data = await get(`contracts/${encodeURIComponent(contractId)}`);
  return contractItemWithCapabilities(data.item, data.capabilities);
}

async function ensureContractFieldsSupported(payload) {
  const details = payload?.contractDetails || {};
  const productLines = payload?.productLines || details.productLines || [];
  const hasCustomProducts = productLines.some(line => line.customizationType === "custom");
  if (!Object.hasOwn(details, "contractAmountOverride") && !Object.hasOwn(details, "projectInfo") && !hasCustomProducts) return;
  // Unified frontend preview may still use an older production API. Never let
  // that API silently replace an explicitly entered amount with the line sum.
  const data = await get("contracts", { pageSize: 1 });
  if (hasCustomProducts && data.capabilities?.productCustomization !== true) {
    throw new Error("产品定制功能尚未发布，请保留草稿，发布后再保存或生成合同文件。");
  }
  if (Object.hasOwn(details, "projectInfo") && data.capabilities?.orderProjectInfo !== true) {
    throw new Error("订单项目资料功能尚未发布，当前可预览编辑效果，暂不能保存或生成合同文件。请保留草稿，发布后再试。");
  }
  if (Object.hasOwn(details, "contractAmountOverride") && data.capabilities?.manualContractAmount !== true) {
    throw new Error("手动合同金额功能尚未发布，当前可预览编辑效果，暂不能保存或生成合同文件。请保留草稿，发布后再试。");
  }
}

export async function createCrmContract(payload) {
  await ensureContractFieldsSupported(payload);
  const data = await post("contracts", payload);
  const item = contractItemWithCapabilities(data.item, data.capabilities);
  if (item && data.opportunity) item.opportunity = data.opportunity;
  return item;
}

export async function updateCrmContract(contractId, payload) {
  await ensureContractFieldsSupported(payload);
  const data = await put(`contracts/${encodeURIComponent(contractId)}`, payload);
  const item = contractItemWithCapabilities(data.item, data.capabilities);
  if (item && data.opportunity) item.opportunity = data.opportunity;
  return item;
}

export function updateCrmContractWorkflow(contractId, action, payload = {}) {
  return updateCrmContract(contractId, { ...payload, action });
}

export function deleteCrmContract(contractId) {
  return remove(`contracts/${encodeURIComponent(contractId)}`);
}

export async function previewCrmContractPdf(contractId, payload) {
  await ensureContractFieldsSupported(payload);
  const data = await post(
    `contracts/${encodeURIComponent(contractId)}/pdf-preview`,
    payload || {},
    { timeoutMs: 60000 },
  );
  return {
    previewUrl: rewriteCrmUrl(String(data.previewUrl || "")),
    filename: String(data.filename || "销售合同预览.pdf"),
    expiresIn: Number(data.expiresIn || 0),
  };
}

export async function uploadOpportunityContractAttachments(files, { opportunityId = "" } = {}) {
  const formData = new FormData();
  Array.from(files || []).forEach((file) => formData.append("files", file));
  if (opportunityId) formData.append("opportunityId", opportunityId);
  const response = await rawWrite("opportunities/contract-attachments/upload", {
    method: "POST",
    body: formData,
  }, 60000);
  const data = await parseJsonSafely(response);
  return Array.isArray(data.items) ? data.items : [];
}

export async function downloadOpportunityContractAttachment(opportunityId, attachmentId) {
  const response = await apiFetchRaw(
    proxyPath(`opportunities/${encodeURIComponent(opportunityId)}/contract-attachments/${encodeURIComponent(attachmentId)}`),
    {},
    null,
    { timeoutMs: 60000 },
  );
  return { blob: await response.blob(), filename: responseFilename(response, "合同文件") };
}

export async function previewOpportunityContractPdf(opportunityId, payload) {
  const data = await post(
    `opportunities/${encodeURIComponent(opportunityId)}/contract-pdf-preview`,
    payload || {},
    { timeoutMs: 60000 },
  );
  return {
    previewUrl: rewriteCrmUrl(String(data.previewUrl || "")),
    filename: String(data.filename || "销售合同预览.pdf"),
    expiresIn: Number(data.expiresIn || 0),
  };
}

function pagedResult(data, params = {}) {
  return {
    items: Array.isArray(data.items) ? data.items : [],
    total: Number(data.total || 0),
    page: Number(data.page || 1),
    pageSize: Number(data.pageSize || params.pageSize || 20),
    totalPages: Number(data.totalPages || 1),
  };
}

export async function loadCrmShipmentContracts(params = {}) {
  return pagedResult(await get("shipment-contracts", params), params);
}

export async function loadCrmShipments(params = {}) {
  return pagedResult(await get("shipments", params), params);
}

export async function createCrmShipment(payload) {
  return (await post("shipments", payload)).item || null;
}

export async function updateCrmShipment(shipmentId, payload) {
  return (await put(`shipments/${encodeURIComponent(shipmentId)}`, payload)).item || null;
}

export async function voidCrmShipment(shipmentId) {
  return (await remove(`shipments/${encodeURIComponent(shipmentId)}`)).item || null;
}

export async function uploadCrmShipmentAttachments(shipmentId, files) {
  const formData = new FormData();
  Array.from(files || []).forEach((file) => formData.append("files", file));
  const response = await rawWrite(`shipments/${encodeURIComponent(shipmentId)}/attachments`, {
    method: "POST",
    body: formData,
  }, 120000);
  return parseJsonSafely(response);
}

export function deleteCrmShipmentAttachment(shipmentId, attachmentId) {
  return remove(`shipments/${encodeURIComponent(shipmentId)}/attachments/${encodeURIComponent(attachmentId)}`);
}

export async function loadCrmInvoiceApplications(params = {}) {
  return pagedResult(await get("invoice-applications", params), params);
}

export async function createCrmInvoiceApplication(payload) {
  return (await post("invoice-applications", payload)).item || null;
}

export async function updateCrmInvoiceApplication(applicationId, payload) {
  return (await put(`invoice-applications/${encodeURIComponent(applicationId)}`, payload)).item || null;
}

export async function loadCrmPaymentRecords(params = {}) {
  return pagedResult(await get("payment-records", params), params);
}

export async function createCrmPaymentRecord(payload) {
  return (await post("payment-records", payload)).item || null;
}

export async function updateCrmPaymentRecord(recordId, payload) {
  return (await put(`payment-records/${encodeURIComponent(recordId)}`, payload)).item || null;
}

async function uploadSingleAttachment(path, file, extra = {}) {
  const formData = new FormData();
  Object.entries(extra).forEach(([key, value]) => formData.append(key, value));
  formData.append("file", file);
  const response = await rawWrite(path, { method: "POST", body: formData }, 60000);
  return parseJsonSafely(response);
}

export async function uploadCrmPaymentRecordAttachment(recordId, file) {
  const data = await uploadSingleAttachment(`payment-records/${encodeURIComponent(recordId)}/attachment`, file);
  return data.attachment || data.item?.attachment || null;
}

export async function uploadCrmInvoiceApplicationAttachment(applicationId, file) {
  const data = await uploadSingleAttachment(`invoice-applications/${encodeURIComponent(applicationId)}/attachment`, file);
  return data.attachment || data.item?.attachment || null;
}

export async function issueCrmInvoiceApplication(applicationId, { file, invoiceNumber = "" }) {
  const data = await uploadSingleAttachment(
    `invoice-applications/${encodeURIComponent(applicationId)}/attachment`,
    file,
    { action: "issue", invoiceNumber: String(invoiceNumber || "").trim() },
  );
  return data.item || null;
}

export async function loadCrmExpenseRecords(params = {}) {
  return pagedResult(await get("expense-records", params), params);
}

export async function loadCrmExpenseRecord(expenseId) {
  return (await get(`expense-records/${encodeURIComponent(expenseId)}`)).item || null;
}

export async function createCrmExpenseRecord(payload) {
  return (await post("expense-records", payload)).item || null;
}

export async function updateCrmExpenseRecord(expenseId, payload) {
  return (await put(`expense-records/${encodeURIComponent(expenseId)}`, payload)).item || null;
}

export function deleteCrmExpenseRecord(expenseId) {
  return remove(`expense-records/${encodeURIComponent(expenseId)}`);
}

export async function uploadCrmExpenseAttachments(expenseId, files) {
  const formData = new FormData();
  Array.from(files || []).forEach((file) => formData.append("files", file));
  const response = await rawWrite(`expense-records/${encodeURIComponent(expenseId)}/attachments`, {
    method: "POST",
    body: formData,
  }, 120000);
  return parseJsonSafely(response);
}

export function deleteCrmExpenseAttachment(expenseId, attachmentId) {
  return remove(`expense-records/${encodeURIComponent(expenseId)}/attachments/${encodeURIComponent(attachmentId)}`);
}
