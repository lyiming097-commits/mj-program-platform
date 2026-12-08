import { TEST_PLATFORM_SESSION } from "./browser-test-helpers.mjs";

// These fixtures model the public response contracts consumed by the Vue
// pages.  They intentionally do not use the legacy workspace-only shape.
export const SMOKE_CUSTOMER = Object.freeze({
  id: "CRM-CUSTOMER-SMOKE-001",
  customerId: "CRM-CUSTOMER-SMOKE-001",
  name: "自动化 CRM 客户",
  fullName: "自动化 CRM 客户有限公司",
  shortName: "CRM客户",
  taxNumber: "91330100SMOKE0001",
  bankName: "自动化银行杭州客户支行",
  bankAccount: "6222020800000000001",
  businessAddress: "杭州市自动化客户路 1 号",
  businessPhone: "0571-88001001",
  province: "浙江省",
  city: "杭州市",
  owner: "自动化验收用户",
  contact: "测试联系人",
  phone: "05710000000",
  canEdit: true,
});

export const SMOKE_PRODUCT = Object.freeze({
  id: "CATALOG-SMOKE-001",
  productId: "CATALOG-SMOKE-001",
  productCode: "MJ-SMOKE-001",
  kingdeeCode: "MJ-SMOKE-001",
  label: "自动化产品",
  name: "自动化产品",
  productName: "自动化产品",
  brand: "迈杰",
  model: "SMOKE-01",
  specification: "SMOKE-01",
  quantityUnit: "件",
  unit: "件",
  unitPrice: 120,
  productType: "standard",
});

const product = {
  productNo: "SMOKE-PRODUCT-001",
  name: "自动化产品",
  specification: "SMOKE-01",
  unit: "件",
  quantity: 2,
  unitPrice: 120,
  amount: 240,
  costPrice: 70,
  currentStep: "assembly",
  currentStepLabel: "装配",
  stepIndex: 2,
  completedQuantity: 0,
  shippedQuantity: 0,
  deliveredQuantity: 0,
  remainingQuantity: 2,
  invoiceRemainingAmount: 240,
  paymentRemainingAmount: 240,
  logisticsStatus: "待发货",
  dueDate: "2099-12-31",
  processHours: { sheet: 1, wood: 1, assembly: 1 },
  splitItems: [],
  workflowStages: [],
  workshopTasks: [],
};

export const SMOKE_ORDER = Object.freeze({
  orderNo: "SMOKE-ORDER-001",
  title: "自动化 CRM 订单",
  projectName: "自动化 CRM 项目",
  customer: SMOKE_CUSTOMER.name,
  customerName: SMOKE_CUSTOMER.name,
  crmCustomerId: SMOKE_CUSTOMER.id,
  crmCustomerSnapshot: { source: "crm", ...SMOKE_CUSTOMER },
  orderType: "external",
  orderTypeLabel: "外部销售订单",
  acceptanceBasis: "crm",
  stage: "running",
  stageLabel: "执行中",
  currentStep: "assembly",
  currentStepLabel: "装配",
  sales: "自动化验收用户",
  owner: "自动化验收用户",
  urgency: "正常",
  paymentTerms: "按合同节点付款",
  shipDate: "2099-12-31",
  daysLeft: 999,
  totalAmount: 240,
  costAmount: 140,
  logisticsStatus: "待发货",
  invoiceStatus: "未开票",
  paymentStatus: "未收款",
  productCount: 1,
  completedProductCount: 0,
  deleted: false,
  version: "1",
  createdAt: "2099-01-01T09:00:00+08:00",
  updatedAt: "2099-01-01T09:00:00+08:00",
  products: [product],
  workflowStages: [],
  records: [],
  expenses: [],
  contract: null,
  shippingRequirements: {
    address: "杭州市自动化测试路 1 号",
    logisticsUnit: "物流发货",
    feeOwner: "客户承担",
    unload: "无需卸货",
    upstairs: "无需上楼",
    installation: "无需安装",
  },
});

const contractOrder = {
  ...SMOKE_ORDER,
  orderNo: "SMOKE-ORDER-CONTRACT",
  title: "合同阶段订单",
  stage: "contract",
  stageLabel: "合同中",
  currentStep: "contract",
  currentStepLabel: "合同",
};
const poolOrder = {
  ...SMOKE_ORDER,
  orderNo: "SMOKE-ORDER-POOL",
  title: "待接单订单",
  stage: "pool",
  stageLabel: "未接单",
  currentStep: "pending",
  currentStepLabel: "接单",
};
const doneOrder = {
  ...SMOKE_ORDER,
  orderNo: "SMOKE-ORDER-DONE",
  title: "已完成订单",
  stage: "done",
  stageLabel: "已完成",
  currentStep: "archive",
  currentStepLabel: "归档",
};

const shipment = {
  id: "SMOKE-SHIPMENT-001",
  shipmentNo: "SMOKE-SHIPMENT-001",
  kind: "order",
  kindLabel: "订单发货",
  orderNo: SMOKE_ORDER.orderNo,
  contractId: SMOKE_ORDER.orderNo,
  contractNo: "",
  projectName: SMOKE_ORDER.projectName,
  customer: SMOKE_CUSTOMER.name,
  customerName: SMOKE_CUSTOMER.name,
  crmCustomerId: SMOKE_CUSTOMER.id,
  crmCustomerSnapshot: { source: "crm", ...SMOKE_CUSTOMER },
  ownerId: "smoke-user",
  owner: "自动化验收用户",
  logisticsMode: "物流发货",
  carrier: "自动化物流",
  trackingNo: "SMOKE-TRACK-001",
  status: "in_transit",
  statusLabel: "运输中",
  feeOwner: "客户承担",
  freightAmount: 20,
  shipmentDate: "2099-01-01",
  shippedAt: "2099-01-01T09:00:00+08:00",
  receivedAt: "",
  deliveryAddress: "自动化验收地址",
  shippingAddress: "自动化验收地址",
  note: "自动化发货记录",
  attachments: [],
  recordStatus: "有效",
  createdByName: "自动化验收用户",
  totalQuantity: 1,
  canEdit: true,
  updatedAt: "2099-01-01T09:00:00+08:00",
  items: [{ id: 1, productNo: product.productNo, productLineId: product.productNo, productName: product.name, kingdeeCode: "MJ-SMOKE-001", specModel: product.specification, contractQuantity: 2, shippedQuantity: 1, quantity: 1, deliveredQuantity: 0, unit: "件" }],
};

const shipmentOrderSummary = {
  id: SMOKE_ORDER.orderNo,
  orderNo: SMOKE_ORDER.orderNo,
  contractId: SMOKE_ORDER.orderNo,
  name: SMOKE_ORDER.projectName,
  projectName: SMOKE_ORDER.projectName,
  customer: SMOKE_CUSTOMER.name,
  customerName: SMOKE_CUSTOMER.name,
  crmCustomerId: SMOKE_CUSTOMER.id,
  crmCustomerSnapshot: { source: "crm", ...SMOKE_CUSTOMER },
  owner: SMOKE_ORDER.owner,
  sales: SMOKE_ORDER.sales,
  businessUserName: SMOKE_ORDER.owner,
  signingDate: "2099-01-01",
  shipmentStatus: "待发货",
  hasProducts: true,
  fullyShipped: false,
  canShip: true,
  totalProductQuantity: 2,
  shippedProductQuantity: 1,
  remainingProductQuantity: 1,
  shipmentCount: 1,
  lastShipmentDate: "2099-01-01",
  contractDetails: { delivery: { address: "自动化验收地址" } },
  shipmentProducts: [{
    productLineId: product.productNo,
    productNo: product.productNo,
    productName: product.name,
    kingdeeCode: "MJ-SMOKE-001",
    specModel: product.specification,
    unit: product.unit,
    currentStep: "warehouse",
    currentStepLabel: "入库",
    contractQuantity: 2,
    shippedQuantity: 1,
    remainingQuantity: 1,
    fullyShipped: false,
  }],
};

const financeTask = {
  taskNo: "SMOKE-FINANCE-001",
  kind: "invoice",
  kindLabel: "开票",
  phase: "application",
  phaseLabel: "申请",
  status: "pending",
  statusLabel: "待申请",
  customer: SMOKE_CUSTOMER.name,
  crmCustomerId: SMOKE_CUSTOMER.id,
  crmCustomerSnapshot: { source: "crm", ...SMOKE_CUSTOMER },
  companyEntityId: "101",
  companyEntitySnapshot: {
    id: 101,
    companyName: "迈杰教育科技有限公司",
    taxNumber: "SMOKE-TAX-A",
    bankName: "自动化银行杭州分行",
    bankAccount: "SMOKE-ACCOUNT-A",
    address: "杭州市自动化主体 A 路 1 号",
    phone: "0571-88000001",
  },
  companyName: "迈杰教育科技有限公司",
  amount: 240,
  invoiceType: "电子发票",
  invoiceAttribute: "材料费",
  requestedBy: "自动化验收用户",
  requestedAt: "2099-01-01T09:00:00+08:00",
  handledBy: "",
  note: "自动化开票申请",
  attachments: [],
  items: [{ orderNo: SMOKE_ORDER.orderNo, productNo: product.productNo, amount: 240, completedAmount: 0 }],
  detail: { nonOrder: false },
};

const paymentReceipt = {
  receiptNo: "SMOKE-RECEIPT-001",
  customer: SMOKE_CUSTOMER.name,
  crmCustomerId: SMOKE_CUSTOMER.id,
  crmCustomerSnapshot: { source: "crm", ...SMOKE_CUSTOMER },
  companyEntityId: "101",
  companyEntitySnapshot: {
    id: 101,
    companyName: "迈杰教育科技有限公司",
    taxNumber: "SMOKE-TAX-A",
    bankName: "自动化银行杭州分行",
    bankAccount: "SMOKE-ACCOUNT-A",
    address: "杭州市自动化主体 A 路 1 号",
    phone: "0571-88000001",
  },
  companyName: "迈杰教育科技有限公司",
  amount: 100,
  allocatedAmount: 100,
  remainingAmount: 0,
  unallocatedAmount: 0,
  receivedAt: "2099-01-01T09:00:00+08:00",
  paymentMethod: "银行转账",
  bankReference: "SMOKE-BANK-001",
  status: "claimed",
  statusLabel: "已收款",
  registeredBy: "自动化验收用户",
  note: "自动化收款登记",
  attachments: [],
  allocations: [{
    id: 1,
    orderNo: SMOKE_ORDER.orderNo,
    productNo: product.productNo,
    amount: 100,
    refundedAmount: 0,
  }],
};

const expense = {
  expenseNo: "SMOKE-EXPENSE-001",
  name: "自动化运输费用",
  category: "运输费用",
  subject: "物流运费",
  companyEntityId: "101",
  companyEntitySnapshot: { id: 101, companyName: "迈杰教育科技有限公司" },
  companyName: "迈杰教育科技有限公司",
  customer: SMOKE_CUSTOMER.name,
  sales: "自动化验收用户",
  amount: 20,
  allocatedAmount: 0,
  remainingAmount: 20,
  status: "pending",
  statusLabel: "待分摊",
  createdBy: "自动化验收用户",
  createdAt: "2099-01-01T09:00:00+08:00",
  updatedAt: "2099-01-01T09:00:00+08:00",
  note: "自动化费用",
  attachments: [],
  allocations: [],
};

const workshopTask = {
  taskNo: "SMOKE-WORKSHOP-001",
  orderNo: SMOKE_ORDER.orderNo,
  productNo: product.productNo,
  productName: product.name,
  processName: "自动化产品·装配",
  workshop: "sheet",
  workshopLabel: "钣金车间",
  status: "in_progress",
  statusLabel: "生产中",
  quantity: 2,
  completedQuantity: 1,
  unit: "件",
  plannedStart: "2099-01-01T08:00:00+08:00",
  expectedFinish: "2099-01-02T17:00:00+08:00",
  owner: "自动化验收用户",
  device: "设备 A",
  assemblyGroup: "",
  detail: {},
  productionTaskSheet: { customerName: SMOKE_CUSTOMER.name, projectName: SMOKE_ORDER.projectName, products: [] },
  reservations: [],
};

const urge = {
  ticketNo: "SMOKE-URGE-001",
  orderNo: SMOKE_ORDER.orderNo,
  orderTitle: SMOKE_ORDER.title,
  productNo: product.productNo,
  stepId: "assembly",
  stepLabel: "装配",
  level: "normal",
  levelLabel: "普通",
  senderId: "smoke-user",
  sender: "自动化验收用户",
  recipientId: "smoke-user",
  recipient: "自动化验收用户",
  content: "请跟进自动化装配任务",
  attachments: [],
  dueDate: "2099-01-03",
  status: "open",
  statusLabel: "待办",
  canComplete: true,
  createdAt: "2099-01-01T09:00:00+08:00",
};

const businessSettings = [
  { key: "internal_order_attributes", value: ["内部研发", "展厅备样"] },
  { key: "contract_signing_units", value: ["迈杰教育", "宝诺智能", "优学时代"] },
  { key: "expense_categories", value: ["运输费用", "安装费用"] },
  { key: "expense_subjects", value: ["物流运费", "安装费"] },
  { key: "invoice_attributes", value: ["材料费", "服务费"] },
  { key: "payment_attributes", value: ["材料费", "服务费"] },
  { key: "invoice_types", value: ["电子发票", "纸质发票"] },
  { key: "payment_methods", value: ["银行转账", "承兑汇票"] },
  { key: "payment_terms", value: ["按合同节点付款", "自动化付款方式"] },
  { key: "logistics_modes", value: ["物流发货", "快递寄送"] },
  { key: "shipping_fee_owners", value: ["客户承担", "供方承担"] },
  { key: "unload_requirements", value: ["无需卸货"] },
  { key: "upstairs_requirements", value: ["无需上楼"] },
  { key: "installation_requirements", value: ["无需安装"] },
  { key: "workflow_timing", value: { standardDays: {}, reminderDays: [7, 3, 1], statisticalYears: [2099] } },
];

const crmCompanyEntityA = {
  id: 101,
  companyName: "迈杰教育科技有限公司",
  category: "迈杰教育",
  taxNumber: "SMOKE-TAX-A",
  bankName: "自动化银行杭州分行",
  bankAccount: "SMOKE-ACCOUNT-A",
  bankAccounts: [
    { bankName: "自动化银行杭州分行", bankAccount: "SMOKE-ACCOUNT-A" },
    { bankName: "自动化银行杭州分行", bankAccount: "00000002" },
  ],
  address: "杭州市自动化主体 A 路 1 号",
  phone: "0571-88000001",
};
const crmCompanyEntityB = {
  id: 202,
  companyName: "宝诺智能科技有限公司",
  category: "宝诺智能",
  taxNumber: "SMOKE-TAX-B",
  bankName: "自动化银行宁波分行",
  bankAccount: "SMOKE-ACCOUNT-B",
  address: "宁波市自动化主体 B 路 2 号",
  phone: "0574-88000002",
};

const crmProject = {
  orderType: "产品销售", projectTime: "2099-06", purchaseNeed: "智慧教室设备采购",
  classroomCount: "2", canParticipate: "讲台", cannotParticipate: "无",
  id: "CRM-OPPORTUNITY-SMOKE-001",
  name: "自动化 CRM 项目",
  customerId: SMOKE_CUSTOMER.id,
  customerName: SMOKE_CUSTOMER.name,
  owner: "自动化验收用户",
  stage: "项目签订",
  status: "active",
  amount: 240,
  totalAmount: 240,
  // CRM historically stored the short category rather than the legal name.
  signingCompany: crmCompanyEntityA.category,
};
const crmSolutionProduct = {
  id: "CRM-SOLUTION-PRODUCT-SMOKE-001",
  opportunityId: crmProject.id,
  productId: SMOKE_PRODUCT.productId,
  label: SMOKE_PRODUCT.label,
  brand: SMOKE_PRODUCT.brand,
  model: SMOKE_PRODUCT.model,
  quantityUnit: SMOKE_PRODUCT.unit,
  unitPrice: SMOKE_PRODUCT.unitPrice,
  quantity: 2,
  isEliminated: false,
};
const crmContract = {
  id: "CRM-CONTRACT-SMOKE-001",
  opportunityId: crmProject.id,
  contractNo: "SMOKE-CONTRACT-001",
  name: "自动化 CRM 合同",
  customerName: SMOKE_CUSTOMER.name,
  status: "signed",
  contractType: "standard",
  totalAmount: 240,
  sellerName: crmCompanyEntityB.companyName,
};

function json(route, body, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

function clone(value) {
  return structuredClone(value);
}

function orderRowsFor(url) {
  const stage = url.searchParams.get("stage") || "";
  const step = url.searchParams.get("step") || "";
  if (stage === "contract" || step === "contract") return [clone(contractOrder)];
  if (stage === "pool") return [clone(poolOrder)];
  if (stage === "done") return [clone(doneOrder)];
  if (step && step !== "assembly") return [];
  return [clone(SMOKE_ORDER), clone(poolOrder), clone(contractOrder)];
}

export async function installProductionOrderMocks(page, { includeWorkspace = true } = {}) {
  const telemetry = {
    workspacePuts: [],
    orderCreates: [],
    crmCustomerUpdates: [],
    requests: [],
  };
  let createdOrder = null;
  let crmCustomer = clone(SMOKE_CUSTOMER);

  await page.route("**/api/feedback/task-summary", async (route) => {
    await json(route, { ok: true, pendingCount: 0 });
  });

  await page.route("**/api/production-order-new/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    const method = request.method();
    telemetry.requests.push({ method, path });

    if (path === "/api/production-order-new/order-applications/directory" && method === "GET") {
      const people = [
        { id: TEST_PLATFORM_SESSION.userId, userId: TEST_PLATFORM_SESSION.userId, name: TEST_PLATFORM_SESSION.name, departments: ["业务部"], pinyin: "zidonghuayanshouyonghu", pinyinInitials: "zdhysyh" },
        { id: "alternate-smoke-user", userId: "alternate-smoke-user", name: "另一位验收用户", departments: ["商务部"], pinyin: "lingyiweiyanshouyonghu", pinyinInitials: "lywysyh" },
      ];
      return json(route, { ok: true, sales: people, handlers: people, orgRevision: "smoke-role-directory-1", capabilities: { orderRoleCandidates: true } });
    }

    const crmParityPrefix = "/api/production-order-new/crm-parity/";
    if (path.startsWith(crmParityPrefix) && method === "GET") {
      const resource = path.slice(crmParityPrefix.length);
      if (resource === "permissions/current") {
        return json(route, {
          ok: true,
          canAccessCrm: true,
          canManageCrm: true,
          permission: "admin",
        });
      }
      if (["contracts", "shipment-contracts", "shipments", "invoice-applications", "payment-records", "expense-records"].includes(resource)) {
        return json(route, { ok: true, items: [], total: 0, page: 1, pageSize: 20, totalPages: 1 });
      }
      if (resource === "opportunities") {
        return json(route, { ok: true, items: [clone(crmProject)] });
      }
      if (resource === "company-entities") {
        return json(route, { ok: true, items: clone([crmCompanyEntityA, crmCompanyEntityB]) });
      }
      if (resource === "customers") {
        return json(route, { ok: true, items: [clone(crmCustomer)], total: 1, page: 1, pageSize: 20 });
      }
      if (resource === "directory/employees") {
        return json(route, { ok: true, items: [] });
      }
      if (resource === "products") {
        return json(route, { ok: true, items: [clone(SMOKE_PRODUCT)], total: 1, page: 1, pageSize: 20 });
      }
      return json(route, { ok: true, items: [], total: 0 });
    }

    if (includeWorkspace && path.endsWith("/bootstrap") && method === "GET") {
      return json(route, { workspace: { revision: "1", data: {} } });
    }
    if (includeWorkspace && path.endsWith("/workspace") && method === "PUT") {
      const payload = request.postDataJSON() || {};
      telemetry.workspacePuts.push(payload);
      return json(route, { ok: true, revision: String(telemetry.workspacePuts.length), data: payload.data || {} });
    }
    if (path.endsWith("/dashboard")) {
      return json(route, {
        ok: true,
        totalOrders: 3,
        stageCounts: { running: 2, contract: 1, pool: 1, done: 1, assembly: 1 },
        stepCounts: { assembly: 1, contract: 1, purchase: 0 },
        overdueCount: 0,
        openUrges: 1,
        activeWorkshopTasks: 1,
        amountSummary: 480,
        filters: { sales: ["自动化验收用户"], owners: ["自动化验收用户"], customers: [SMOKE_CUSTOMER.name] },
      });
    }
    if (path === "/api/production-order-new/orders" && method === "POST") {
      const payload = request.postDataJSON() || {};
      telemetry.orderCreates.push(payload);
      createdOrder = {
        ...clone(SMOKE_ORDER),
        ...payload,
        orderNo: payload.orderNo || "SMOKE-CREATED-001",
        title: payload.title || "新建订单",
        customer: payload.customer || SMOKE_CUSTOMER.name,
        customerName: payload.customer || SMOKE_CUSTOMER.name,
        crmCustomerId: payload.crmCustomerId || SMOKE_CUSTOMER.id,
        crmCustomerSnapshot: payload.crmCustomerSnapshot || { source: "crm", ...SMOKE_CUSTOMER },
        products: (payload.products || []).map((item, index) => ({
          ...clone(product),
          ...item,
          productNo: item.productNo || `${payload.orderNo || "SMOKE-CREATED"}-P${index + 1}`,
          amount: Number(item.quantity || 0) * Number(item.unitPrice || 0),
        })),
      };
      return json(route, { ok: true, created: true, item: createdOrder }, 201);
    }
    if (path === "/api/production-order-new/orders" && method === "GET") {
      const rows = createdOrder ? [clone(createdOrder), ...orderRowsFor(url)] : orderRowsFor(url);
      return json(route, { ok: true, items: rows, total: rows.length, page: 1, pageSize: 100 });
    }
    if (path.startsWith("/api/production-order-new/orders/") && method === "GET") {
      const requested = decodeURIComponent(path.split("/").at(-1));
      const item = requested === createdOrder?.orderNo ? createdOrder : requested === SMOKE_ORDER.orderNo ? SMOKE_ORDER : orderRowsFor(new URL(`${url.origin}/?stage=${requested === contractOrder.orderNo ? "contract" : ""}`))[0] || SMOKE_ORDER;
      return json(route, { ok: true, item: clone(item) });
    }
    if (path === "/api/production-order-new/crm-customers" && method === "GET") {
      return json(route, { ok: true, items: [clone(crmCustomer)], total: 1, page: 1, pageSize: 30 });
    }
    if (path.startsWith("/api/production-order-new/crm-customers/") && method === "GET") {
      return json(route, { ok: true, item: clone(crmCustomer), contacts: [], visits: [], opportunities: [clone(crmProject)], wonOpportunities: [clone(crmProject)] });
    }
    if (path.startsWith("/api/production-order-new/crm-customers/") && method === "POST") {
      const payload = request.postDataJSON() || {};
      telemetry.crmCustomerUpdates.push({ customerId: crmCustomer.id, payload: clone(payload) });
      crmCustomer = {
        ...crmCustomer,
        ...payload,
        id: crmCustomer.id,
        customerId: crmCustomer.id,
        canEdit: true,
      };
      return json(route, { ok: true, item: clone(crmCustomer) });
    }
    if (path === "/api/production-order-new/crm-project-opportunities" && method === "GET") {
      return json(route, { ok: true, items: [clone(crmProject)], total: 1, page: 1, pageSize: 20, totalPages: 1 });
    }
    if (path === `/api/production-order-new/crm-project-opportunities/${crmProject.id}` && method === "GET") {
      return json(route, { ok: true, item: clone(crmProject), products: [clone(crmSolutionProduct)] });
    }
    if (path === `/api/production-order-new/crm-project-opportunities/${crmProject.id}/solution-products`) {
      return json(route, { ok: true, items: [clone(crmSolutionProduct)], products: [clone(crmSolutionProduct)], total: 1 });
    }
    if (path === `/api/production-order-new/crm-project-opportunities/${crmProject.id}/contracts`) {
      return json(route, { ok: true, items: [clone(crmContract)], total: 1 });
    }
    if (path.startsWith("/api/production-order-new/crm-opportunity-controls/")) {
      return json(route, { ok: true, item: { lockEnabled: true, lockStatus: "unlocked", products: [] } });
    }
    if (path === "/api/production-order-new/product-catalog" && method === "GET") {
      return json(route, { ok: true, items: [clone(SMOKE_PRODUCT)], total: 1, page: 1, pageSize: 20, totalPages: 1 });
    }
    if (path === "/api/production-order-new/crm-contracts" && method === "GET") {
      return json(route, { ok: true, items: [clone(crmContract)], total: 1, page: 1, pageSize: 20, totalPages: 1 });
    }
    if (path.startsWith("/api/production-order-new/crm-contracts/") && method === "GET") {
      return json(route, { ok: true, item: clone(crmContract) });
    }
    if (path === "/api/production-order-new/crm-company-entities" && method === "GET") {
      // Keep B first so the opportunity's historical category must resolve A;
      // a naive "first entity" fallback would make the smoke test fail.
      return json(route, { ok: true, items: clone([crmCompanyEntityB, crmCompanyEntityA]) });
    }
    if (path.startsWith("/api/production-order-new/crm-company-entities/") && method === "GET") {
      const requested = decodeURIComponent(path.split("/").at(-1));
      const entity = [crmCompanyEntityA, crmCompanyEntityB].find((item) => String(item.id) === requested);
      return entity
        ? json(route, { ok: true, item: clone(entity) })
        : json(route, { ok: false, error: "CRM 我司主体不存在" }, 404);
    }
    if (path === "/api/production-order-new/business-settings" && method === "GET") {
      return json(route, { ok: true, items: clone(businessSettings), values: Object.fromEntries(businessSettings.map((item) => [item.key, clone(item.value)])) });
    }
    if (path === "/api/production-order-new/contract-approval/directory" && method === "GET") {
      return json(route, { ok: true, items: [
        { id: TEST_PLATFORM_SESSION.actorUserId, name: TEST_PLATFORM_SESSION.actorName, departments: ["业务部"], rawName: TEST_PLATFORM_SESSION.actorName },
        { id: "alternate-smoke-user", name: "另一位验收用户", departments: ["生产部"], rawName: "另一位验收用户" },
      ] });
    }
    if (path === "/api/production-order-new/business-roles" && method === "GET") {
      return json(route, { ok: true, items: [] });
    }
    if (path === "/api/production-order-new/shipment-orders" && method === "GET") {
      return json(route, { ok: true, items: [clone(shipmentOrderSummary)], total: 1, page: 1, pageSize: 100, totalPages: 1 });
    }
    if (path === "/api/production-order-new/shipments" && method === "GET") {
      return json(route, { ok: true, items: [clone(shipment)], total: 1, page: 1, pageSize: 100, totalPages: 1, statistics: { byCustomer: [], totalFreight: 20 } });
    }
    if (path === `/api/production-order-new/shipments/${shipment.shipmentNo}` && method === "GET") {
      return json(route, { ok: true, item: clone({
        ...shipment,
        shippingAddress: "自动化验收地址",
        contact: "验收联系人",
        revisions: [{
          id: 1,
          actorId: "smoke-user",
          actorName: "自动化验收用户",
          beforeState: { trackingNo: "SMOKE-TRACK-000" },
          afterState: { trackingNo: shipment.trackingNo },
          createdAt: "2099-01-01T09:01:00+08:00",
        }],
      }) });
    }
    if (path === "/api/production-order-new/finance/invoice/tasks" && method === "GET") {
      return json(route, { ok: true, items: [clone(financeTask)], total: 1, statistics: { byCustomer: [], taskCount: 1, requestedAmount: 240, completedAmount: 0, pendingAmount: 240 } });
    }
    if (path === "/api/production-order-new/finance/payment/tasks" && method === "GET") {
      return json(route, { ok: true, items: [{ ...clone(financeTask), taskNo: "SMOKE-PAYMENT-001", kind: "payment", kindLabel: "收款" }], total: 1, statistics: { byCustomer: [], taskCount: 1, requestedAmount: 240, completedAmount: 0, pendingAmount: 240 } });
    }
    if (path === "/api/production-order-new/payment-receipts" && method === "GET") {
      return json(route, { ok: true, items: [clone(paymentReceipt)], total: 1 });
    }
    if (path === "/api/production-order-new/expenses" && method === "GET") {
      return json(route, { ok: true, items: [clone(expense)], total: 1, statistics: { byCategory: [{ category: "运输费用", amount: 20, count: 1, orderCount: 1 }], totalAmount: 20, allocationCount: 1 } });
    }
    if (path === "/api/production-order-new/bonuses" && method === "GET") {
      return json(route, { ok: true, summary: { orderCount: 1, eligibleOrders: [{ orderNo: SMOKE_ORDER.orderNo, orderLabel: SMOKE_ORDER.title, amount: 240, salesAmount: 240, ownFactoryAmount: 0, netProfitAmount: 100, salesBonus: 2, ownProductBonus: 0, netProfitBonus: 5 }], salesAmount: 240, ownFactoryAmount: 0, expenseAmount: 20, totalBonus: 7, rates: { salesRate: 1, ownRate: 1, profitRate: 5 } }, history: [] });
    }
    if (path === "/api/production-order-new/workshop-tasks" && method === "GET") {
      return json(route, { ok: true, items: [clone(workshopTask)], total: 1 });
    }
    if (path === "/api/production-order-new/workshop-resources" && method === "GET") {
      return json(route, { ok: true, items: [{ resourceNo: "SMOKE-RESOURCE-001", workshop: "sheet", resourceType: "device", resourceTypeLabel: "设备", name: "设备 A", capacity: 1, dailyHours: 8, hasActiveFault: false }], total: 1 });
    }
    if (path === "/api/production-order-new/workshop-faults" && method === "GET") {
      return json(route, { ok: true, items: [], total: 0 });
    }
    if (path === "/api/production-order-new/urge-tasks" && method === "GET") {
      return json(route, { ok: true, items: [clone(urge)], total: 1 });
    }
    if (path === "/api/production-order-new/customer-relations" && method === "GET") {
      return json(route, {
        ok: true,
        filters: { customers: [SMOKE_CUSTOMER.name], sales: ["自动化验收用户"] },
        summary: { orderCount: 1, orderAmount: 240, shipmentDue: 2, shipmentDone: 0, shipmentPending: 2, invoiceDue: 240, invoiceDone: 0, invoicePending: 240, paymentDue: 240, paymentDone: 0, paymentPending: 240, expenseAmount: 20 },
        orders: [clone(SMOKE_ORDER)],
        subjects: { contracts: [clone(crmContract)], shipments: [clone(shipment)], invoices: [clone(financeTask)], payments: [], expenses: [clone(expense)], urges: [clone(urge)] },
      });
    }
    // Mutation endpoints are intentionally harmless; individual smoke tests
    // inspect the captured request where a write is part of the flow.
    return json(route, { ok: true, item: clone(SMOKE_ORDER), items: [], total: 0 });
  });

  return { telemetry, getCreatedOrder: () => clone(createdOrder) };
}

export { SMOKE_ORDER as smokeOrder };
export const smokeOrders = Object.freeze({ contractOrder, poolOrder, doneOrder });
export const smokeData = Object.freeze({
  shipment,
  financeTask,
  expense,
  workshopTask,
  urge,
  crmProject,
  crmSolutionProduct,
  crmContract,
  crmCompanyEntityA,
  crmCompanyEntityB,
  businessSettings,
});
export const smokeSession = TEST_PLATFORM_SESSION;
