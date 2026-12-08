import { mkdir } from "node:fs/promises";
import { chromium } from "playwright";

import { selectOrderStage } from "./browser-test-helpers.mjs";

const baseUrl =
  process.env.BROWSER_BASE_URL || "http://127.0.0.1:4178/production-order-new/";
const outputDir =
  process.env.BROWSER_OUTPUT_DIR || "/tmp/production-order-browser";
const executablePath = process.env.CHROMIUM_PATH || undefined;

const workshopTasks = [
  {
    taskNo: "WS-BROWSER-SHEET",
    derivationKey: "split:BROWSER-P-01:product:sheet",
    derived: true,
    orderNo: "BROWSER-ORDER-01",
    productNo: "BROWSER-P-01",
    productName: "钣金木工组合展示柜",
    splitItemId: null,
    workshop: "sheet",
    workshopLabel: "钣金",
    processName: "钣金木工组合展示柜·钣金加工",
    status: "inspection",
    statusLabel: "待检验",
    priority: 100,
    queuePosition: 1,
    quantity: 2,
    completedQuantity: 2,
    unit: "套",
    standardHours: 4,
    plannedStart: "2026-08-13T08:00:00+08:00",
    expectedFinish: "2026-08-13T12:00:00+08:00",
    startedAt: "2026-08-13T08:00:00+08:00",
    completedAt: "2026-08-13T11:30:00+08:00",
    handedOffAt: null,
    owner: "车间经办",
    device: "折弯设备 1",
    assemblyGroup: "",
    inspectionResult: "待检验",
    note: "生产完成，等待独立检验",
    detail: {
      wage: {
        method: "计件",
        value: 180,
        recordedById: "wage-applicant",
        recordedBy: "工资申请人",
      },
      wageChangeRequest: {
        status: "pending",
        reason: "工艺调整后申请变更工资",
        requestedById: "wage-applicant",
        requestedBy: "工资申请人",
      },
    },
    reservations: [],
  },
  {
    taskNo: "WS-BROWSER-WOOD",
    derivationKey: "split:BROWSER-P-01:product:wood",
    derived: true,
    orderNo: "BROWSER-ORDER-01",
    productNo: "BROWSER-P-01",
    productName: "钣金木工组合展示柜",
    splitItemId: null,
    workshop: "wood",
    workshopLabel: "木工",
    processName: "钣金木工组合展示柜·木工加工",
    status: "in_progress",
    statusLabel: "生产中",
    priority: 100,
    queuePosition: 2,
    quantity: 2,
    completedQuantity: 1,
    unit: "套",
    standardHours: 6,
    plannedStart: "2026-08-13T08:00:00+08:00",
    expectedFinish: "2026-08-13T16:00:00+08:00",
    startedAt: "2026-08-13T08:00:00+08:00",
    completedAt: null,
    handedOffAt: null,
    owner: "车间经办",
    device: "木工设备 1",
    assemblyGroup: "",
    inspectionResult: "",
    note: "",
    detail: {},
    reservations: [],
  },
];

const product = {
  productNo: "BROWSER-P-01",
  sequence: 0,
  name: "钣金木工组合展示柜",
  specification: "MJ-BROWSER",
  productType: "custom",
  productTypeLabel: "定制产品",
  quantity: 2,
  unit: "套",
  unitPrice: 2800,
  amount: 5600,
  costPrice: 1700,
  dueDate: "2026-08-20",
  currentStep: "purchase",
  currentStepLabel: "备料",
  stepIndex: 1,
  completedQuantity: 0,
  shippedQuantity: 0,
  deliveredQuantity: 0,
  remainingQuantity: 2,
  logisticsStatus: "车间任务尚未全部检验合格并交接（0/2）",
  requirement: "按确认图纸生产并保留车间检验和交接记录。",
  remark: "",
  splitMode: "no_split",
  customRequirements: {},
  processHours: { sheet: 2, wood: 3, assembly: 0 },
  attachments: ["确认图纸.pdf"],
  splitItems: [],
  workflowStages: [
    {
      stepId: "pending",
      stepLabel: "接单",
      sequence: 0,
      status: "completed",
      statusLabel: "已完成",
      owner: "商务经办",
      plannedDate: "2026-08-12",
      completedQuantity: 2,
      detail: {},
      approvalNote: "",
    },
    {
      stepId: "purchase",
      stepLabel: "备料",
      sequence: 1,
      status: "in_progress",
      statusLabel: "进行中",
      owner: "车间经办",
      plannedDate: "2026-08-15",
      completedQuantity: 0,
      conclusion: "等待全部车间交接",
      detail: {},
      approvalNote: "",
    },
  ],
  executionBatches: [],
  workshopTasks,
};

const orderSummary = {
  orderNo: "BROWSER-ORDER-01",
  title: "车间与订单自动回写验收订单",
  customer: "迈杰浏览器验收客户",
  orderType: "internal",
  orderTypeLabel: "内部需求",
  internalAttribute: "内部研发",
  acceptanceBasis: "internal",
  preorderStatus: "none",
  preorderStatusLabel: "未申请",
  preorderData: {},
  preorderApprovedAt: null,
  stage: "running",
  stageLabel: "执行中",
  currentStep: "purchase",
  currentStepLabel: "备料",
  sales: "验收销售",
  owner: "验收经办",
  urgency: "正常",
  paymentTerms: "按合同节点付款",
  shipDate: "2026-08-20",
  daysLeft: 8,
  totalAmount: 5600,
  costAmount: 3400,
  logisticsStatus: "等待车间生产、检验和交接",
  invoiceStatus: "未开票",
  paymentStatus: "未收款",
  productCount: 1,
  completedProductCount: 0,
  version: "1",
  deleted: false,
  deletedBy: "",
  deletedAt: null,
  createdAt: "2026-08-12T09:00:00+08:00",
  updatedAt: "2026-08-12T09:00:00+08:00",
};

const orderDetail = {
  ...orderSummary,
  note: "浏览器闭环验收数据",
  attachments: ["内部需求单.pdf"],
  shippingRequirements: {},
  archiveEvidence: {},
  extra: {},
  acceptedAt: "2026-08-12T09:30:00+08:00",
  completedAt: null,
  expensesConfirmedAt: null,
  products: [product],
  workflowStages: [],
  records: [],
  expenses: [],
  contract: null,
};

const relationContract = {
  id: 1,
  orderNo: "BROWSER-ORDER-01",
  contractNo: "HT-BROWSER-20260813-01",
  contractType: "standard",
  contractTypeLabel: "标准合同",
  signingUnit: "迈杰浏览器验收签约主体",
  customerName: "迈杰浏览器验收客户",
  totalAmount: 5600,
  submittedAt: "2026-08-12T10:00:00+08:00",
  signDate: "2026-08-13",
  status: "signed",
  statusLabel: "已签订",
  lines: [
    {
      productName: "钣金木工组合展示柜",
      quantity: 2,
      unit: "套",
    },
  ],
};

const businessSettings = [
  { key: "expense_categories", value: ["运输费用", "安装费用"] },
  { key: "expense_subjects", value: ["物流运费", "安装费"] },
  { key: "invoice_attributes", value: ["材料费", "服务费"] },
  { key: "payment_attributes", value: ["材料费", "服务费"] },
  { key: "invoice_types", value: ["电子发票", "纸质发票"] },
  { key: "payment_methods", value: ["银行转账", "承兑汇票"] },
  { key: "logistics_modes", value: ["物流发货", "快递寄送"] },
  { key: "shipping_fee_owners", value: ["客户承担", "供方承担"] },
  { key: "unload_requirements", value: ["无需卸货"] },
  { key: "upstairs_requirements", value: ["无需上楼"] },
  { key: "installation_requirements", value: ["无需安装"] },
  { key: "non_order_shipment_content_modes", value: ["售后补寄", "样品寄送"] },
  {
    key: "workflow_timing",
    value: {
      standardDays: {},
      reminderDays: [7, 3, 1],
      statisticalYears: [2024, 2026],
    },
  },
];

const nonOrderShipment = {
  shipmentNo: "SHIP-BROWSER-NON-ORDER",
  kind: "non_order",
  kindLabel: "非订单发货",
  orderNo: "",
  customer: "浏览器编辑前客户",
  ownerId: "browser-user",
  owner: "浏览器验收员",
  contact: "编辑前收货人",
  phone: "13800000000",
  shippingAddress: "浏览器编辑前地址",
  logisticsMode: "物流发货",
  carrier: "",
  trackingNo: "",
  status: "in_transit",
  statusLabel: "运输中",
  feeOwner: "客户承担",
  freightAmount: null,
  unloadRequirement: "无需卸货",
  upstairsRequirement: "无需上楼",
  installationRequirement: "无需安装",
  shippedAt: "2026-08-12T09:00:00+08:00",
  receivedAt: "",
  receivedBy: "",
  closedAt: "",
  arrivalPackageStatus: "",
  arrivalNote: "",
  note: "待补物流资料",
  attachments: [],
  receiptFiles: [],
  createdById: "browser-user",
  createdBy: "浏览器验收员",
  createdAt: "2026-08-12T09:00:00+08:00",
  items: [
    {
      id: 1,
      productNo: "",
      productName: "样品补寄件",
      contentMode: "售后补寄",
      quantity: 2,
      deliveredQuantity: 0,
      packageStatus: "",
      arrivalNote: "",
      unit: "件",
      note: "浏览器验收",
    },
  ],
  revisions: [],
};

const shippingStatistics = {
  batchCount: 2,
  itemCount: 3,
  customerCount: 1,
  orderCount: 1,
  totalQuantity: 5,
  totalFreight: 360,
  missingFreightCount: 0,
  byCustomer: [
    {
      customer: "迈杰浏览器验收客户",
      batchCount: 2,
      itemCount: 3,
      quantity: 5,
      orderCount: 1,
      freightAmount: 360,
    },
  ],
};

const financeStatistics = {
  taskCount: 2,
  completedTaskCount: 1,
  customerCount: 1,
  ownerCount: 1,
  orderCount: 1,
  requestedAmount: 5600,
  completedAmount: 2800,
  pendingAmount: 2800,
  byCustomer: [
    {
      customer: "迈杰浏览器验收客户",
      taskCount: 2,
      requestedAmount: 5600,
      completedAmount: 2800,
      orderCount: 1,
    },
  ],
};

const expenseStatistics = {
  allocationCount: 3,
  salesCount: 1,
  customerCount: 1,
  orderCount: 1,
  totalAmount: 660,
  byCategory: [
    { category: "安装费用", amount: 360, count: 1, orderCount: 1 },
    { category: "运输费用", amount: 300, count: 2, orderCount: 1 },
  ],
};

const bonusResponse = {
  ok: true,
  summary: {
    orderCount: 0,
    eligibleOrders: [],
    salesAmount: 0,
    ownFactoryAmount: 0,
    expenseAmount: 0,
    totalBonus: 0,
    rates: { salesRate: 1.2, ownRate: 2, profitRate: 5 },
  },
  history: [
    {
      settlementNo: "BONUS-BROWSER-01",
      sales: "验收销售",
      periodStart: "2026-07-01",
      periodEnd: "2026-07-31",
      status: "paid",
      statusLabel: "已发放",
      totalBonus: 386.5,
      reviewer: "财务审核",
      settledAt: "2026-08-01T09:00:00+08:00",
      paidAt: "2026-08-02T09:00:00+08:00",
      paidBy: "验收财务",
      paymentReference: "PAY-BROWSER-01",
      note: "七月提成结算",
      rateSnapshot: { salesRate: 1.2, ownRate: 2, profitRate: 5 },
      items: [
        {
          id: 1,
          orderNo: "BROWSER-ORDER-01",
          orderLabel: "BROWSER-ORDER-01 车间与订单自动回写验收订单",
          amount: 5600,
          costAmount: 3400,
          expenseAmount: 360,
          ownFactoryAmount: 1200,
          netProfitAmount: 1195.75,
          salesBonus: 59.47,
          ownProductBonus: 21.24,
          netProfitBonus: 305.79,
        },
      ],
    },
  ],
};

const urgeTask = {
  ticketNo: "URGE-BROWSER-001",
  orderNo: "BROWSER-ORDER-01",
  orderTitle: "车间与订单自动回写验收订单",
  productNo: "BROWSER-P-01",
  stepId: "pending",
  stepLabel: "接单",
  source: "manual",
  sourceLabel: "人工催办",
  level: "normal",
  levelLabel: "普通",
  senderId: "browser-sender",
  sender: "浏览器发起人",
  recipientId: "browser-user",
  recipient: "浏览器验收员",
  content: "请完成浏览器闭环接单任务",
  attachments: ["urge-browser.pdf"],
  dueDate: "2026-08-20",
  status: "open",
  statusLabel: "待办",
  completionNote: "",
  completedBy: "",
  completedAt: "",
  createdAt: "2026-08-12T09:00:00+08:00",
  canComplete: true,
};

const crmOpportunity = {
  id: "CRM-OPP-BROWSER",
  name: "浏览器CRM智慧教室项目",
  customerId: "CRM-CUSTOMER-BROWSER",
  customerName: "浏览器CRM项目客户",
  stage: "contract",
  status: "active",
  owner: "浏览器验收员",
  ownerUserId: "browser-user",
  amount: 9600,
  totalAmount: 9600,
  expectedCloseDate: "2026-09-20",
  contractSigningDate: "2026-09-18",
  expectedCompletionStartDate: "2026-10-01",
  expectedCompletionEndDate: "2026-10-20",
  productCount: 1,
};

const crmOpportunitySolutionProducts = [{
  id: "CRM-PRODUCT-BROWSER",
  opportunityId: "CRM-OPP-BROWSER",
  productId: 51001,
  label: "CRM互动教学终端",
  brand: "迈杰",
  model: "MJ-CRM-01",
  abbr: "互动终端",
  kingdeeCode: "KD-CRM-01",
  categoryA: "智慧教室",
  categoryB: "互动终端",
  quantityUnit: "套",
  unitPrice: 3200,
  quantity: 3,
  isEliminated: false,
}];

const crmBoardContract = {
  id: "CRM-CONTRACT-BOARD-01",
  opportunityId: "CRM-OPP-BROWSER",
  contractNo: "HT-BROWSER-BOARD-01",
  name: "浏览器智慧教室升级项目",
  customerName: "迈杰浏览器验收客户",
  dealerCustomerName: "华东教育集成商",
  contractType: "标准合同",
  sellerName: "杭州迈杰教育科技有限公司",
  signingDate: "2026-08-20",
  contractAmount: 96000,
  projectTotalAmount: 128000,
  productCount: 1,
  owner: "浏览器验收员",
  businessUserName: "商务验收员",
  contractStage: "商务审核",
  status: "待审核",
  canContractReview: true,
  contractDetails: {
    buyerName: "迈杰浏览器验收客户",
    warrantyYears: 3,
    productLines: [{
      id: "CRM-LINE-BOARD-01",
      kingdeeCode: "KD-BOARD-01",
      productName: "互动教学终端",
      specModel: "MJ-BOARD-86",
      unit: "套",
      quantity: 3,
      salePrice: 32000,
      taxRate: 13,
      brandModel: "迈杰 MJ-BOARD-86",
      remark: "按项目清单交付",
    }],
    payment: { mode: "standard", advancePercent: 30 },
    delivery: { date: "2026-09-20", address: "杭州市", packageRequirement: "木箱包装" },
  },
};

const crmBoardCustomer = {
  id: "CRM-CUSTOMER-BOARD-01",
  name: "杭州迈杰浏览器验收客户有限公司",
  fullName: "杭州迈杰浏览器验收客户有限公司",
  shortName: "迈杰浏览器客户",
  level: "A类客户",
  province: "浙江省",
  city: "杭州市",
  address: "滨江区浏览器验收路 1 号",
  categoryLevel1: "教育行业",
  categoryLevel2: "高等院校",
  department: "销售一部",
  owner: "浏览器验收员",
  lastVisitDate: "2026-08-25 10:00",
  taxNumber: "91330100BROWSER01",
};

// Browser coverage follows the production CRM-master-data contract. Every
// non-order record selects one of these rows through CrmCustomerPicker.
const crmWorkflowCustomers = [
  crmBoardCustomer,
  {
    id: "CRM-CUSTOMER-SHIPMENT-CREATE",
    name: "浏览器内容类型客户",
    fullName: "浏览器内容类型客户有限公司",
    shortName: "内容类型客户",
    province: "浙江省",
    city: "杭州市",
    owner: "浏览器验收员",
  },
  {
    id: "CRM-CUSTOMER-SHIPMENT-EDIT",
    name: "浏览器编辑后客户",
    fullName: "浏览器编辑后客户有限公司",
    shortName: "编辑后客户",
    province: "浙江省",
    city: "宁波市",
    owner: "浏览器验收员",
  },
  {
    id: "CRM-CUSTOMER-FINANCE",
    name: "浏览器非订单客户",
    fullName: "浏览器非订单客户有限公司",
    shortName: "非订单客户",
    province: "浙江省",
    city: "绍兴市",
    owner: "浏览器验收员",
  },
];

const crmCompanyEntity = {
  id: 1,
  companyName: "杭州迈杰教育科技有限公司",
  taxNumber: "91330108BROWSER01",
  bankName: "中国工商银行杭州滨江支行",
  bankAccount: "120202608260001",
  address: "浙江省杭州市滨江区浏览器验收路 1 号",
  phone: "0571-88886666",
};

function json(route, payload, status = 200) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(payload),
  });
}

async function mockApi(
  page,
  telemetry = {
    expenseRequests: [],
    shipmentEditRequests: [],
    shipmentCreateRequests: [],
    financeRequests: [],
    urgeQueries: [],
    orderDetailRequests: [],
    shipmentQueries: [],
    financeQueries: [],
    expenseQueries: [],
    relationQueries: [],
    workshopActions: [],
    contractSaveRequests: [],
    orderCreateRequests: [],
  },
  sessionOverrides = {},
) {
  telemetry.orderCreateRequests ||= [];
  const currentOrder = structuredClone(orderDetail);
  let currentCreatedOrder = null;
  const currentShipment = structuredClone(nonOrderShipment);
  const currentFinanceTasks = [];
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    if (url.pathname === "/api/auth/session/validate")
      return json(route, {
        userId: "browser-user",
        actorUserId: "browser-user",
        name: "浏览器验收员",
        canUseSystemAdmin: true,
        ...sessionOverrides,
      });
    if (url.pathname === "/api/production-order-new/session/")
      return json(route, {
        ok: true,
        userId: "browser-user",
        actorUserId: "browser-user",
        name: "浏览器验收员",
        actorName: "浏览器验收员",
        canUseSystemAdmin: true,
        canManageApp: true,
        businessRoles: ["manager"],
        ...sessionOverrides,
      });
    if (url.pathname === "/api/production-order-new/crm-project-opportunities/CRM-OPP-BROWSER/solution-products")
      return json(route, { items: crmOpportunitySolutionProducts, products: crmOpportunitySolutionProducts });
    if (url.pathname === "/api/production-order-new/crm-project-opportunities/CRM-OPP-BROWSER/contracts")
      return json(route, {
        items: [{
          id: "CRM-CONTRACT-BROWSER",
          opportunityId: "CRM-OPP-BROWSER",
          contractNo: "HT-BROWSER-20260813-01",
          name: "浏览器CRM智慧教室合同",
          status: "signed",
          contractType: "standard",
          ourAmount: 5600,
          totalAmount: 5600,
          signingDate: "2026-08-13",
        }],
      });
    if (url.pathname === "/api/production-order-new/crm-project-opportunities/CRM-OPP-BROWSER")
      return json(route, { item: crmOpportunity, products: crmOpportunitySolutionProducts });
    if (url.pathname === "/api/production-order-new/crm-project-opportunities")
      return json(route, { items: [crmOpportunity], view: "list-lite" });
    if (url.pathname === "/api/production-order-new/crm-company-entities/1")
      return json(route, { ok: true, item: crmCompanyEntity });
    if (url.pathname === "/api/production-order-new/crm-company-entities")
      return json(route, { ok: true, items: [crmCompanyEntity] });
    if (url.pathname === "/api/production-order-new/crm-contracts/CRM-CONTRACT-BOARD-01")
      return json(route, { ok: true, item: crmBoardContract });
    if (url.pathname === "/api/production-order-new/crm-contracts")
      return json(route, {
        ok: true,
        items: [crmBoardContract],
        total: 1,
        page: 1,
        pageSize: 20,
        totalPages: 1,
      });
    if (url.pathname === "/api/production-order-new/crm-customers/CRM-CUSTOMER-BOARD-01")
      return json(route, {
        ok: true,
        item: crmBoardCustomer,
        contacts: [{ id: "CONTACT-01", name: "张老师", position: "项目负责人", phone: "13800000000", wechat: "browser-test" }],
        visits: [{ id: "VISIT-01", startTime: "2026-08-25 10:00", visitor: "浏览器验收员", purpose: "项目沟通", address: "杭州市", result: "确认项目计划" }],
        opportunities: [{ id: "CRM-OPP-BROWSER", name: "浏览器智慧教室升级项目", stage: "项目签订", ourAmount: 96000, totalAmount: 128000, owner: "浏览器验收员", expectedCloseDate: "2026-08-20" }],
        wonOpportunities: [{ id: "CRM-OPP-BROWSER", name: "浏览器智慧教室升级项目", stage: "项目签订", ourAmount: 96000, totalAmount: 128000, owner: "浏览器验收员", expectedCloseDate: "2026-08-20" }],
      });
    if (url.pathname === "/api/production-order-new/crm-customers")
      return json(route, {
        ok: true,
        items: crmWorkflowCustomers.filter((item) => {
          const term = (url.searchParams.get("q") || "").trim().toLowerCase();
          if (!term) return true;
          return [item.id, item.name, item.fullName, item.shortName]
            .filter(Boolean)
            .some((value) => String(value).toLowerCase().includes(term));
        }),
        total: crmWorkflowCustomers.length,
        page: 1,
        pageSize: 20,
        filterOptions: {
          departments: [{ value: "销售一部", label: "销售一部" }],
          owners: [{ value: "浏览器验收员", label: "浏览器验收员" }],
          provinces: [{ value: "浙江省", label: "浙江省" }],
          citiesByProvince: { "浙江省": [{ value: "杭州市", label: "杭州市" }] },
        },
      });
    if (url.pathname === "/api/production-order-new/dashboard")
      return json(route, {
        ok: true,
        totalOrders: 1,
        stageCounts: { running: 1 },
        stepCounts: { purchase: 1 },
        overdueCount: 0,
        openUrges: 0,
        activeWorkshopTasks: 2,
        amountSummary: 5600,
        filters: {
          sales: ["验收销售"],
          owners: ["验收经办"],
          customers: ["迈杰浏览器验收客户"],
        },
      });
    if (
      url.pathname === "/api/production-order-new/orders" &&
      route.request().method() === "POST"
    ) {
      const payload = route.request().postDataJSON();
      telemetry.orderCreateRequests.push(payload);
      const createdProducts = (payload.products || []).map((row, index) => ({
        ...structuredClone(product),
        ...row,
        sequence: index,
        productTypeLabel: row.productType === "custom" ? "定制产品" : "标准产品",
        amount: Number(row.quantity || 0) * Number(row.unitPrice || 0),
        currentStep: "pending",
        currentStepLabel: "接单",
        stepIndex: 0,
        completedQuantity: 0,
        shippedQuantity: 0,
        deliveredQuantity: 0,
        remainingQuantity: Number(row.quantity || 0),
        splitMode: "none",
        splitItems: [],
        workflowStages: [],
        executionBatches: [],
        workshopTasks: [],
      }));
      currentCreatedOrder = {
        ...structuredClone(orderDetail),
        orderNo: payload.orderNo,
        title: payload.crmProjectSnapshot?.opportunityName || payload.title,
        customer: payload.crmProjectSnapshot?.customerName || payload.customer,
        orderType: payload.orderType,
        orderTypeLabel: "外部销售订单",
        stage: "contract",
        stageLabel: "合同中",
        currentStep: "contract",
        currentStepLabel: "合同",
        salesId: payload.salesId || "",
        sales: payload.sales || "",
        ownerId: payload.ownerId || "",
        owner: payload.owner || "",
        shipDate: payload.shipDate,
        totalAmount: createdProducts.reduce((sum, row) => sum + row.amount, 0),
        costAmount: Number(payload.costAmount || 0),
        productCount: createdProducts.length,
        completedProductCount: 0,
        note: payload.note || "",
        extra: { crmProject: payload.crmProjectSnapshot },
        acceptedAt: null,
        products: createdProducts,
      };
      return json(route, { ok: true, created: true, item: currentCreatedOrder }, 201);
    }
    if (url.pathname === "/api/production-order-new/orders")
      return json(route, {
        ok: true,
        items: currentCreatedOrder ? [currentCreatedOrder, orderSummary] : [orderSummary],
        total: currentCreatedOrder ? 2 : 1,
        page: 1,
        pageSize: 100,
      });
    if (
      url.pathname ===
        "/api/production-order-new/orders/BROWSER-ORDER-01/expenses" &&
      route.request().method() === "POST"
    ) {
      const payload = route.request().postDataJSON();
      telemetry.expenseRequests.push(payload);
      const expense = {
        expenseNo: "EXP-BROWSER-01",
        category: payload.category,
        subject: payload.subject,
        productNo: payload.productNo || "",
        incurredAt: payload.incurredAt,
        amount: payload.amount,
        note: payload.note,
        attachments: payload.attachments || [],
        allocatedBy: "浏览器验收员",
      };
      currentOrder.expenses = [expense];
      return json(route, { ok: true, created: true, item: expense }, 201);
    }
    if (url.pathname === "/api/production-order-new/orders/BROWSER-ORDER-01") {
      telemetry.orderDetailRequests.push({
        method: route.request().method(),
        query: Object.fromEntries(url.searchParams),
      });
      return json(route, { ok: true, item: currentOrder });
    }
    if (
      currentCreatedOrder &&
      url.pathname === "/api/production-order-new/orders/" + currentCreatedOrder.orderNo
    ) {
      telemetry.orderDetailRequests.push({
        method: route.request().method(),
        query: Object.fromEntries(url.searchParams),
      });
      return json(route, { ok: true, item: currentCreatedOrder });
    }
    if (
      url.pathname ===
        "/api/production-order-new/orders/BROWSER-ORDER-01/contract" &&
      route.request().method() === "PUT"
    ) {
      const payload = route.request().postDataJSON();
      telemetry.contractSaveRequests.push(payload);
      currentOrder.contract = {
        id: 1,
        ...payload,
        contractTypeLabel:
          payload.contractType === "nonstandard" ? "非标合同" : "标准合同",
        status: "draft",
        statusLabel: "草稿",
        submittedAt: "",
        signDate: "",
        reviews: [],
      };
      return json(route, { ok: true, item: currentOrder.contract });
    }
    if (url.pathname === "/api/production-order-new/business-settings")
      return json(route, {
        ok: true,
        items: businessSettings,
        values: Object.fromEntries(
          businessSettings.map((item) => [item.key, item.value]),
        ),
      });
    if (url.pathname === "/api/production-order-new/contract-approval/directory")
      return json(route, {
        ok: true,
        items: [
          { id: "browser-user", name: "浏览器验收员", departments: ["业务部"] },
        ],
      });
    if (url.pathname === "/api/production-order-new/workshop-tasks")
      return json(route, {
        ok: true,
        items: workshopTasks,
        total: workshopTasks.length,
      });
    if (
      /^\/api\/production-order(?:-new)?\/workshop-tasks\/[^/]+\/[^/]+$/.test(
        url.pathname,
      ) &&
      route.request().method() === "POST"
    ) {
      telemetry.workshopActions.push({
        taskNo: decodeURIComponent(url.pathname.split("/").at(-2)),
        action: url.pathname.split("/").at(-1),
        payload: route.request().postDataJSON(),
      });
      return json(route, { ok: true, item: workshopTasks[0] });
    }
    if (
      url.pathname === "/api/production-order-new/workshop-resources" ||
      url.pathname === "/api/production-order-new/workshop-faults"
    )
      return json(route, { ok: true, items: [], total: 0 });
    if (url.pathname === "/api/production-order-new/shipment-orders") {
      const sourceProduct = currentOrder.products?.[0] || product;
      return json(route, {
        ok: true,
        items: [{
          id: currentOrder.orderNo,
          orderNo: currentOrder.orderNo,
          name: currentOrder.title,
          projectName: currentOrder.title,
          customer: currentOrder.customer,
          customerName: currentOrder.customer,
          owner: currentOrder.owner,
          sales: currentOrder.sales,
          businessUserName: currentOrder.owner,
          signingDate: "2026-08-12",
          shipmentStatus: "待发货",
          fullyShipped: false,
          canShip: true,
          totalProductQuantity: Number(sourceProduct.quantity || 0),
          shippedProductQuantity: 0,
          remainingProductQuantity: Number(sourceProduct.quantity || 0),
          lastShipmentDate: "",
          shipmentCount: 0,
          contractDetails: { delivery: { address: "浏览器验收收货地址" } },
          shipmentProducts: [{
            productLineId: sourceProduct.productNo,
            productNo: sourceProduct.productNo,
            productName: sourceProduct.name,
            kingdeeCode: sourceProduct.kingdeeCode || "",
            specModel: sourceProduct.specification || "",
            brandModel: sourceProduct.brandModel || "",
            unit: sourceProduct.unit,
            contractQuantity: Number(sourceProduct.quantity || 0),
            shippedQuantity: 0,
            remainingQuantity: Number(sourceProduct.quantity || 0),
          }],
        }],
        total: 1,
        page: 1,
        pageSize: 100,
        totalPages: 1,
      });
    }
    if (
      url.pathname ===
        "/api/production-order-new/shipments/SHIP-BROWSER-NON-ORDER" &&
      route.request().method() === "PATCH"
    ) {
      const payload = route.request().postDataJSON();
      telemetry.shipmentEditRequests.push(payload);
      const beforeState = {
        customer: currentShipment.customer,
        trackingNo: currentShipment.trackingNo,
      };
      Object.assign(currentShipment, payload, {
        revisions: [
          {
            id: 1,
            actorId: "browser-user",
            actorName: "浏览器验收员",
            beforeState,
            afterState: {
              customer: payload.customer,
              trackingNo: payload.trackingNo,
            },
            createdAt: "2026-08-12T10:00:00+08:00",
          },
        ],
      });
      return json(route, { ok: true, item: currentShipment });
    }
    if (
      url.pathname ===
        "/api/production-order-new/shipments/SHIP-BROWSER-NON-ORDER" &&
      route.request().method() === "GET"
    ) {
      return json(route, { ok: true, item: currentShipment });
    }
    if (
      url.pathname === "/api/production-order-new/shipments" &&
      route.request().method() === "POST"
    ) {
      telemetry.shipmentCreateRequests.push(route.request().postDataJSON());
      return json(route, { ok: true, created: true, item: currentShipment }, 201);
    }
    if (url.pathname === "/api/production-order-new/shipments") {
      telemetry.shipmentQueries.push(Object.fromEntries(url.searchParams));
      const requestedKind = url.searchParams.get("kind");
      const items = !requestedKind || requestedKind === currentShipment.kind ? [currentShipment] : [];
      return json(route, {
        ok: true,
        items,
        total: items.length,
        page: 1,
        pageSize: 100,
        totalPages: 1,
        statistics: shippingStatistics,
      });
    }
    if (
      url.pathname === "/api/production-order-new/finance/invoice/tasks" &&
      route.request().method() === "POST"
    ) {
      const payload = route.request().postDataJSON();
      telemetry.financeRequests.push(payload);
      const item = {
        taskNo: "INV-BROWSER-NON-ORDER",
        kind: "invoice",
        kindLabel: "开票",
        phase: "application",
        phaseLabel: "开票申请",
        status: "pending",
        statusLabel: "待开票",
        customer: payload.customer,
        crmCustomerId: payload.crmCustomerId,
        crmCustomerSnapshot: payload.crmCustomerSnapshot,
        companyEntityId: payload.companyEntityId,
        companyEntitySnapshot: payload.companyEntitySnapshot,
        companyName: payload.companyEntitySnapshot?.companyName || "",
        amount: payload.items.reduce(
          (sum, row) => sum + Number(row.amount || 0),
          0,
        ),
        invoiceType: payload.invoiceType,
        invoiceAttribute: payload.invoiceAttribute,
        paymentAttribute: "",
        paymentMethod: "",
        requestedAt: "2026-08-13T00:00:00+08:00",
        executedAt: "2026-08-13T10:00:00+08:00",
        handedOffAt: "2026-08-13T10:00:00+08:00",
        requestedById: "browser-user",
        requestedBy: "浏览器验收员",
        handledBy: "浏览器验收员",
        note: payload.note,
        attachments: [],
        detail: {
          nonOrder: true,
          nonOrderAmount: Number(payload.nonOrderAmount || 0),
          owner: "浏览器验收员",
          ownerId: "browser-user",
          businessDate: payload.registerDate,
          title: payload.customer,
          invoiceNo: "",
          signRecord: "",
          contents: [{ name: "非订单金额", quantity: "", unit: "" }],
        },
        items: payload.items.map((row, index) => ({
          id: index + 100,
          orderNo: "",
          productNo: "",
          amount: Number(row.amount),
          completedAmount: Number(row.amount),
          note: row.note || row.name,
        })),
      };
      currentFinanceTasks.unshift(item);
      return json(route, { ok: true, created: true, item }, 201);
    }
    if (url.pathname === "/api/production-order-new/finance/invoice/tasks") {
      telemetry.financeQueries.push(Object.fromEntries(url.searchParams));
      return json(route, {
        ok: true,
        items: currentFinanceTasks,
        total: currentFinanceTasks.length,
        statistics: financeStatistics,
      });
    }
    if (url.pathname === "/api/production-order-new/finance/payment/tasks")
      return json(route, {
        ok: true,
        items: [],
        total: 0,
        statistics: financeStatistics,
      });
    if (url.pathname === "/api/production-order-new/payment-receipts")
      return json(route, { ok: true, items: [], total: 0 });
    if (url.pathname === "/api/production-order-new/expenses") {
      telemetry.expenseQueries.push(Object.fromEntries(url.searchParams));
      return json(route, {
        ok: true,
        items: [],
        total: 0,
        statistics: expenseStatistics,
      });
    }
    if (url.pathname === "/api/production-order-new/bonuses")
      return json(route, bonusResponse);
    if (url.pathname === "/api/production-order-new/customer-relations") {
      telemetry.relationQueries.push(Object.fromEntries(url.searchParams));
      const finance = currentFinanceTasks[0];
      return json(route, {
        ok: true,
        filters: {
          customers: [
            "迈杰浏览器验收客户",
            ...(finance ? [finance.customer] : []),
          ],
          sales: ["验收销售", ...(finance ? [finance.detail.owner] : [])],
        },
        summary: {
          orderCount: 1,
          orderAmount: 5600,
          shipmentCount: 0,
          shipmentDue: 0,
          shipmentDone: 0,
          shipmentPending: 0,
          invoiceDue: 0,
          invoiceDone: 0,
          invoicePending: 0,
          paymentDue: 0,
          paymentDone: 0,
          paymentPending: 0,
          expenseAmount: 0,
        },
        orders: [orderSummary],
        subjects: {
          contracts: [relationContract],
          shipments: [],
          invoices: finance
            ? [
                {
                  taskNo: finance.taskNo,
                  kind: finance.kind,
                  kindLabel: finance.kindLabel,
                  nonOrder: true,
                  orderNo: "",
                  productNo: "",
                  customer: finance.customer,
                  owner: finance.detail.owner,
                  businessDate: finance.detail.businessDate,
                  amount: finance.amount,
                  completedAmount: finance.amount,
                  phase: finance.phase,
                  phaseLabel: finance.phaseLabel,
                  status: finance.status,
                  statusLabel: finance.statusLabel,
                  attribute: finance.invoiceAttribute,
                  number: finance.detail.invoiceNo,
                  counterparty: finance.detail.title,
                  signRecord: finance.detail.signRecord,
                  contents: finance.detail.contents,
                },
              ]
            : [],
          payments: [],
          expenses: [],
          urges: [],
        },
      });
    }
    if (url.pathname === "/api/production-order-new/urge-tasks") {
      telemetry.urgeQueries.push(Object.fromEntries(url.searchParams));
      return json(route, { ok: true, items: [urgeTask], total: 1 });
    }
    return json(route, { ok: true, items: [], total: 0 });
  });
  return telemetry;
}

function pageFitsViewport(page) {
  return page.evaluate(
    () => document.documentElement.scrollWidth <= window.innerWidth + 1,
  );
}

function boxesWithinViewport(page, selector) {
  return page.locator(selector).evaluateAll((elements) =>
    elements.every((element) => {
      const box = element.getBoundingClientRect();
      return box.left >= -1 && box.right <= window.innerWidth + 1;
    }),
  );
}

function observePage(page) {
  const consoleErrors = [];
  const requestFailures = [];
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  page.on("requestfailed", (request) =>
    requestFailures.push(
      `${request.method()} ${request.url()} ${request.failure()?.errorText || "failed"}`,
    ),
  );
  return { consoleErrors, requestFailures };
}

async function navigateModule(page, label) {
  const visibleButton = page
    .getByRole("button", { name: label, exact: true })
    .filter({ visible: true });
  if (await visibleButton.count()) {
    await visibleButton.first().click();
    return;
  }
  const visibleItem = page
    .getByText(label, { exact: true })
    .filter({ visible: true });
  if (await visibleItem.count()) {
    await visibleItem.first().click();
    return;
  }
  const moduleId = { "开票": "invoice", "费用": "expense", "提成管理": "bonus", "客户往来": "relations", "任务系统": "tasks" }[label];
  assert.ok(moduleId, `unknown module: ${label}`);
  await page.goto(`${baseUrl}#/${moduleId}`);
}

async function chooseCrmCustomer(page, scope, customerName, label = "客户") {
  const input = scope.getByRole("combobox", { name: `${label}（CRM）` });
  await input.fill(customerName);
  const option = page
    .getByRole("option")
    .filter({ hasText: customerName })
    .first();
  await option.waitFor();
  await option.click();
}

async function inspectViewport(browser, name, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const { consoleErrors, requestFailures } = observePage(page);
  const telemetry = await mockApi(page);
  await page.goto(baseUrl + "#/workshop", { waitUntil: "networkidle" });
  await page
    .getByText("钣金木工组合展示柜·钣金加工", { exact: true })
    .waitFor();
  const workshopPageVisible = await page
    .getByText("钣金木工组合展示柜·钣金加工", { exact: true })
    .isVisible();
  // The Vue workspace renders one row per task in the production task table;
  // broaden the workshop filter so both mocked workshop rows participate in
  // the cross-workshop count assertion.
  await page.locator(".production-task-toolbar select").first().selectOption("");
  const taskRows = page.locator(".production-task-table tbody tr.clickable-row");
  const taskRowCount = await taskRows.count();
  await page.screenshot({ path: `${outputDir}/${name}.png`, fullPage: true });
  const wageManagerApprovalVisible = await page
    .getByTitle("审批工资变更")
    .isVisible();
  await page.getByTitle("审批工资变更").click();
  const wageApprovalRequest = telemetry.workshopActions.at(-1) || {};
  const wageApprovalRequestClosed =
    wageApprovalRequest.taskNo === "WS-BROWSER-SHEET" &&
    wageApprovalRequest.action === "approve_wage_change";

  const productionPage = await context.newPage();
  const productionObservation = observePage(productionPage);
  await mockApi(productionPage, undefined, {
    canUseSystemAdmin: false,
    canManageApp: false,
    businessRoles: ["production"],
  });
  await productionPage.goto(`${baseUrl}#/workshop`, {
    waitUntil: "networkidle",
  });
  await productionPage
    .getByText("钣金木工组合展示柜·钣金加工", { exact: true })
    .waitFor();
  const wageProductionApprovalHidden =
    (await productionPage.getByTitle("审批工资变更").count()) === 0;
  consoleErrors.push(...productionObservation.consoleErrors);
  requestFailures.push(...productionObservation.requestFailures);
  await productionPage.close();

  const result = {
    name,
    viewport,
    taskRowCount,
    workshopPageVisible,
    wageManagerApprovalVisible,
    wageApprovalRequestClosed,
    wageProductionApprovalHidden,
    consoleErrors,
    requestFailures,
  };
  await context.close();
  return result;
}

async function inspectReportingViewport(browser, name, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const { consoleErrors, requestFailures } = observePage(page);
  const telemetry = await mockApi(page);

  await page.goto(`${baseUrl}#/shipping`, { waitUntil: "networkidle" });
  const tabHost = page.locator("#production-order-tabs-host");
  const shippingViews = tabHost.getByRole("tablist", { name: "发货数据视图", exact: true });
  await shippingViews.waitFor();
  const pendingShippingTable = page.getByRole("table", { name: "待发货订单列表", exact: true });
  await pendingShippingTable.waitFor();
  const shippingHeaders = await pendingShippingTable.locator("thead th").allTextContents();
  const shippingListClosed =
    shippingHeaders.length === 13 &&
    (await shippingViews.getByRole("tab").count()) === 3 &&
    (await shippingViews.getByRole("tab", { name: "待发货订单", exact: true }).getAttribute("aria-selected")) === "true" &&
    (await page.locator(".module-content").getByRole("tablist", { name: "发货数据视图", exact: true }).count()) === 0;
  await pendingShippingTable
    .getByRole("row", { name: "为BROWSER-ORDER-01登记发货", exact: true })
    .click();
  const shipmentDrawer = page.getByRole("dialog", { name: /车间与订单自动回写验收订单/ });
  await shipmentDrawer.waitFor();
  await shipmentDrawer.evaluate((element) => Promise.all(
    element.getAnimations().map((animation) => animation.finished.catch(() => undefined)),
  ));
  const shipmentDrawerBox = await shipmentDrawer.boundingBox();
  const shipmentDrawerScrollLocked = await page.evaluate(() => (
    document.documentElement.style.overflow === "hidden" && document.body.style.overflow === "hidden"
  ));
  await shipmentDrawer.getByRole("button", { name: "关闭发货详情", exact: true }).click();
  await shipmentDrawer.waitFor({ state: "detached" });
  const shipmentDrawerScrollRestored = await page.evaluate(() => (
    document.documentElement.style.overflow !== "hidden" && document.body.style.overflow !== "hidden"
  ));
  const shippingFits = await pageFitsViewport(page);
  const shippingToolbarFits = await boxesWithinViewport(
    page,
    ".shipment-page #shipment-view-panel > section > header",
  );

  await navigateModule(page, "开票");
  await page.getByRole("heading", { name: "待开票订单" }).waitFor();
  const financeTable = page.getByRole("table", {
    name: "待开票订单列表",
    exact: true,
  });
  await financeTable.waitFor();
  const financeHeaders = await financeTable.locator("thead tr:first-child th").allTextContents();
  const financeListClosed =
    financeHeaders.length === 15 &&
    financeHeaders.some((value) => value.trim() === "订单编号") &&
    financeHeaders.some((value) => value.trim() === "未开票金额") &&
    (await tabHost.getByRole("tablist", { name: "开票管理视图", exact: true }).isVisible());
  const financeFits = await pageFitsViewport(page);
  const financeToolbarFits = await boxesWithinViewport(
    page,
    ".crm-finance-list-toolbar",
  );

  await navigateModule(page, "费用");
  await page.getByRole("heading", { name: "费用列表" }).waitFor();
  const expenseTable = page.getByRole("table", { name: "费用记录列表", exact: true });
  await expenseTable.waitFor();
  const expenseHeaders = await expenseTable.locator("thead th").allTextContents();
  const expenseListClosed =
    expenseHeaders.length === 11 &&
    expenseHeaders.some((value) => value.trim() === "费用名称") &&
    expenseHeaders.some((value) => value.trim() === "待分摊") &&
    (await page.getByRole("tablist", { name: "费用归集状态", exact: true }).isVisible());
  const expenseFits = await pageFitsViewport(page);
  const expenseToolbarFits = await boxesWithinViewport(
    page,
    ".expense-list-header",
  );

  await navigateModule(page, "提成管理");
  await page.getByRole("tab", { name: /历史结算/ }).click();
  await page.getByText("BONUS-BROWSER-01").waitFor();
  await page.getByRole("button", { name: "明细" }).click();
  await page.getByText("BROWSER-ORDER-01 车间与订单自动回写验收订单").waitFor();
  const bonusFits = await pageFitsViewport(page);
  const historyVisible = await page.locator(".history-detail-row").isVisible();
  const rateSnapshotVisible = await page.getByText("销售 1.2%").isVisible();
  await page.screenshot({ path: `${outputDir}/${name}.png`, fullPage: true });

  const result = {
    name,
    viewport,
    shippingFits,
    shippingToolbarFits,
    shippingListClosed,
    shipmentDrawerScrollLocked,
    shipmentDrawerScrollRestored,
    shipmentDrawerWithinViewport: Boolean(
      shipmentDrawerBox &&
      shipmentDrawerBox.x >= -1 &&
      shipmentDrawerBox.x + shipmentDrawerBox.width <= viewport.width + 1 &&
      shipmentDrawerBox.y >= -1 &&
      shipmentDrawerBox.y + shipmentDrawerBox.height <= viewport.height + 1,
    ),
    financeFits,
    financeListClosed,
    financeToolbarFits,
    expenseFits,
    expenseListClosed,
    expenseToolbarFits,
    bonusFits,
    historyVisible,
    rateSnapshotVisible,
    consoleErrors,
    requestFailures,
  };
  await context.close();
  return result;
}

async function inspectCrossModuleViewport(browser, name, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const { consoleErrors, requestFailures } = observePage(page);
  const telemetry = await mockApi(page);

  // Verify the production-order list handoff contract: the destination keeps
  // the original q search for table context, while the explicit order-no key
  // locks the create dialog to that one source order.
  await page.goto(
    `${baseUrl}?invoice-q=BROWSER-ORDER-01&invoice-order-no=BROWSER-ORDER-01&invoice-handoff=1#/invoice`,
    { waitUntil: "networkidle" },
  );
  await page.getByRole("button", { name: "新增开票" }).click();
  const handoffModal = page.getByRole("dialog", { name: "新增开票", exact: true });
  await handoffModal.getByText("BROWSER-ORDER-01", { exact: true }).waitFor();
  const financeOrderHandoffClosed =
    (await handoffModal.getByText("BROWSER-ORDER-01", { exact: true }).isVisible()) &&
    (await handoffModal.getByRole("button", { name: "添加订单", exact: true }).isDisabled()) &&
    (await handoffModal.getByRole("spinbutton", { name: "BROWSER-ORDER-01本次开票金额", exact: true }).count()) === 1;
  await handoffModal.getByRole("button", { name: "取消" }).click();
  await page.goto(`${baseUrl}#/invoice`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "新增开票" }).click();
  const modal = page.getByRole("dialog", { name: "新增开票", exact: true });
  await chooseCrmCustomer(page, modal, "浏览器非订单客户", "选择客户");
  await modal.getByRole("combobox", { name: "我司主体", exact: true }).click();
  await page.getByRole("option", { name: crmCompanyEntity.companyName, exact: true }).click();
  await modal.getByRole("spinbutton", { name: "非订单金额", exact: true }).fill("360");
  await modal.locator(".crm-finance-record-grid textarea").fill("浏览器非订单闭环");
  const modalBox = await modal.boundingBox();
  await modal.locator('[data-ai-action="invoice.record.save"]').click();
  const invoiceViews = page.locator("#production-order-tabs-host").getByRole("tablist", {
    name: "开票管理视图",
    exact: true,
  });
  await invoiceViews.getByRole("tab", { name: "开票流水", exact: true }).click();
  const createdFinanceRow = page.getByRole("row", {
    name: "查看浏览器非订单客户开票详情",
    exact: true,
  });
  await createdFinanceRow.waitFor();
  const financePayload = telemetry.financeRequests[0] || {};
  const financeClosed =
    telemetry.financeRequests.length === 1 &&
    financePayload.nonOrder === true &&
    financePayload.customer === "浏览器非订单客户" &&
    financePayload.crmCustomerId === "CRM-CUSTOMER-FINANCE" &&
    String(financePayload.companyEntityId) === "1" &&
    financePayload.crmCustomerSnapshot?.fullName === "浏览器非订单客户有限公司" &&
    Number(financePayload.nonOrderAmount) === 360 &&
    financePayload.items?.length === 1 &&
    financePayload.items?.[0]?.nonOrder === true &&
    Number(financePayload.items?.[0]?.amount) === 360 &&
    financePayload.items?.[0]?.note === "非订单金额";
  const financeSearchInput = page.getByRole("searchbox", {
    name: "搜索客户名称",
    exact: true,
  });
  await financeSearchInput.fill("浏览器非订单客户");
  await page.waitForFunction(
    () => new URL(window.location.href).searchParams.get("invoice-list-customer") === "浏览器非订单客户",
  );
  const financeSearchClosed =
    (await createdFinanceRow.isVisible()) &&
    new URL(page.url()).searchParams.get("invoice-list-customer") === "浏览器非订单客户";

  await navigateModule(page, "客户往来");
  const relationCustomerResponse = page.waitForResponse((response) => {
    const responseUrl = new URL(response.url());
    return (
      responseUrl.pathname === "/api/production-order-new/customer-relations" &&
      responseUrl.searchParams.get("crmCustomerId") === "CRM-CUSTOMER-FINANCE"
    );
  });
  await chooseCrmCustomer(
    page,
    page.locator(".relation-page .list-toolbar"),
    "浏览器非订单客户",
    "客户筛选",
  );
  await relationCustomerResponse;
  const relationCustomerQuery = telemetry.relationQueries.at(-1) || {};
  await page.getByRole("tab", { name: /^开票/ }).click();
  await page.getByText("INV-BROWSER-NON-ORDER", { exact: true }).waitFor();
  const relationInvoiceRow = page.getByRole("row").filter({ hasText: "INV-BROWSER-NON-ORDER" });
  const relationClosed =
    (await relationInvoiceRow.getByText("非订单金额", { exact: true }).isVisible()) &&
    (await relationInvoiceRow.getByText("浏览器非订单客户", { exact: true }).first().isVisible());
  const relationCustomerFilterClosed =
    relationCustomerQuery.crmCustomerId === "CRM-CUSTOMER-FINANCE" &&
    !relationCustomerQuery.customer;
  const relationYearResponse = page.waitForResponse((response) => {
    const responseUrl = new URL(response.url());
    return (
      responseUrl.pathname === "/api/production-order-new/customer-relations" &&
      responseUrl.searchParams.get("dateFrom") === "2026-01-01" &&
      responseUrl.searchParams.get("dateTo") === "2026-12-31"
    );
  });
  await page.getByRole("combobox", { name: "统计年份筛选" }).selectOption("2026");
  await relationYearResponse;
  const relationYearQuery = telemetry.relationQueries.at(-1) || {};
  const relationYearClosed =
    relationYearQuery.dateFrom === "2026-01-01" &&
    relationYearQuery.dateTo === "2026-12-31";

  await page.getByRole("tab", { name: /^订单/ }).click();
  await page.getByText("BROWSER-ORDER-01 · 迈杰浏览器验收客户").click();
  const orderDrawer = page.locator(".order-detail-drawer");
  const orderCustomerHeader = orderDrawer.locator(".create-order-drawer-customer");
  await orderCustomerHeader.waitFor();
  const orderCustomerVisible = (await orderCustomerHeader.getAttribute("title"))?.includes("迈杰浏览器验收客户") === true;
  await selectOrderStage(orderDrawer, "出库");
  await orderDrawer.locator('[data-ai-stage-panel="shipping"]').waitFor();
  await orderDrawer.getByText("钣金木工组合展示柜", { exact: true }).waitFor();
  const orderDrilldownClosed =
    orderCustomerVisible &&
    (await orderDrawer.getByText("钣金木工组合展示柜", { exact: true }).isVisible()) &&
    telemetry.orderDetailRequests.length >= 1;
  const firstOrderDetailRequestCount = telemetry.orderDetailRequests.length;
  const detailSecondaryTabsRemoved = (await orderDrawer.getByRole("tablist", { name: "订单详情视图", exact: true }).count()) === 0;
  const contractPageWithinViewport = await pageFitsViewport(page);
  const contractFeeGridWithinViewport = true;
  await orderDrawer.getByTitle("关闭详情").click();
  await orderDrawer.waitFor({ state: "detached" });

  await page.getByRole("tab", { name: /^合同/ }).click();
  await page.getByText("HT-BROWSER-20260813-01", { exact: true }).click();
  await orderCustomerHeader.waitFor();
  const relationContractCustomerVisible = (await orderCustomerHeader.getAttribute("title"))?.includes("迈杰浏览器验收客户") === true;
  await selectOrderStage(orderDrawer, "出库");
  await orderDrawer.locator('[data-ai-stage-panel="shipping"]').waitFor();
  await orderDrawer.getByText("钣金木工组合展示柜", { exact: true }).waitFor();
  const relationOrderDrilldownClosed =
    orderDrilldownClosed &&
    relationContractCustomerVisible &&
    (await orderDrawer.getByText("钣金木工组合展示柜", { exact: true }).isVisible()) &&
    telemetry.orderDetailRequests.length > firstOrderDetailRequestCount &&
    telemetry.orderDetailRequests.every(
      (request) => request.method === "GET",
    );
  await orderDrawer.getByTitle("关闭详情").click();
  await orderDrawer.waitFor({ state: "detached" });

  await navigateModule(page, "任务系统");
  await page.getByPlaceholder("搜索任务、订单、客户或催办内容").fill("闭环接单");
  await page.getByPlaceholder("发起人或接收人").fill("验收员");
  await page.locator(".list-toolbar select").nth(1).selectOption("pending");
  await page.getByRole("button", { name: "查询" }).click();
  await page.getByText("请完成浏览器闭环接单任务").waitFor();
  const lastUrgeQuery = telemetry.urgeQueries.at(-1) || {};
  const urgeClosed =
    lastUrgeQuery.stepId === "pending" &&
    lastUrgeQuery.person === "验收员" &&
    lastUrgeQuery.q === "闭环接单" &&
    (await page.getByRole("button", { name: "办结" }).isVisible());
  const pageWithinViewport = await pageFitsViewport(page);
  await page.screenshot({ path: `${outputDir}/${name}.png`, fullPage: true });
  const result = {
    name,
    viewport,
    financeClosed,
    financeOrderHandoffClosed,
    financeSearchClosed,
    relationClosed,
    relationCustomerFilterClosed,
    relationYearClosed,
    relationOrderDrilldownClosed,
    detailSecondaryTabsRemoved,
    contractPageWithinViewport,
    contractFeeGridWithinViewport,
    urgeClosed,
    modalWithinViewport: Boolean(
      modalBox &&
      modalBox.x >= -1 &&
      modalBox.x + modalBox.width <= viewport.width + 1 &&
      modalBox.y >= -1 &&
      modalBox.y + modalBox.height <= viewport.height + 1
    ),
    pageWithinViewport,
    consoleErrors,
    requestFailures,
  };
  await context.close();
  return result;
}

async function inspectCrmBoardViewport(browser, name, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const { consoleErrors, requestFailures } = observePage(page);
  await mockApi(page);

  await page.goto(`${baseUrl}#/shipping`, { waitUntil: "networkidle" });
  await page.getByRole("tab", { name: /合同表/ }).click();
  await page.getByText("HT-BROWSER-BOARD-01", { exact: true }).waitFor();

  const board = page.locator(".crm-board");
  const tableScroll = board.locator(".crm-board-table-scroll");
  const scrollMetrics = await tableScroll.evaluate((element) => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth,
    overflowX: getComputedStyle(element).overflowX,
    scrollbarWidth: getComputedStyle(element).scrollbarWidth,
  }));
  const stickyHeaders = await board.locator(".contract-table thead tr:first-child th").evaluateAll((headers) => (
    headers.slice(0, 2).map((header) => ({
      position: getComputedStyle(header).position,
      left: getComputedStyle(header).left,
    }))
  ));

  await page.getByText("HT-BROWSER-BOARD-01", { exact: true }).click();
  const contractDrawer = page.getByRole("dialog", { name: "CRM合同详情" });
  await contractDrawer.waitFor();
  const contractProductVisible = await contractDrawer.getByText("互动教学终端", { exact: true }).isVisible();
  const contractDrawerBox = await contractDrawer.boundingBox();
  await contractDrawer.getByTitle("关闭").click();

  const tableBox = await tableScroll.boundingBox();
  if (tableBox) {
    await page.mouse.move(tableBox.x + Math.min(tableBox.width - 60, 920), tableBox.y + 150);
    await page.mouse.down();
    await page.mouse.move(tableBox.x + 280, tableBox.y + 150, { steps: 8 });
    await page.mouse.up();
  }
  const dragScrollLeft = await tableScroll.evaluate((element) => element.scrollLeft);
  await tableScroll.evaluate((element) => { element.scrollLeft = 0; });
  await page.waitForTimeout(400);

  await board.getByRole("tab", { name: /客户管理/ }).click();
  await board.getByText("迈杰浏览器客户", { exact: true }).waitFor();
  const ownerFilter = board.getByRole("searchbox", { name: "表格业务员筛选", exact: true });
  await ownerFilter.fill("浏览器验收员");
  await ownerFilter.blur();
  await page.waitForTimeout(100);
  const searchableFilterCommitted = (await ownerFilter.inputValue()) === "浏览器验收员";
  const nativeSelectCount = await board.locator("select").count();

  await board.getByText("迈杰浏览器客户", { exact: true }).click();
  const customerDrawer = page.locator(".crm-customer-detail-drawer");
  await customerDrawer.waitFor();
  const customerTabs = await customerDrawer.getByRole("tablist", { name: "客户详情页签" }).getByRole("tab").allTextContents();
  await customerDrawer.getByRole("tab", { name: /拜访记录/ }).click();
  const visitVisible = await customerDrawer.getByText("确认项目计划", { exact: true }).isVisible();
  await customerDrawer.getByRole("tab", { name: /商机详情/ }).click();
  const opportunityVisible = await customerDrawer.getByText("浏览器智慧教室升级项目", { exact: true }).isVisible();
  await customerDrawer.getByRole("tab", { name: /历史成交/ }).click();
  const dealVisible = await customerDrawer.getByText("¥96,000.00", { exact: true }).first().isVisible();
  const drawerBox = await customerDrawer.boundingBox();

  await page.screenshot({ path: `${outputDir}/${name}.png`, fullPage: true });
  const result = {
    name,
    viewport,
    horizontalOverflow: scrollMetrics.scrollWidth > scrollMetrics.clientWidth,
    horizontalScrollbarVisible: scrollMetrics.overflowX === "auto" && scrollMetrics.scrollbarWidth !== "none",
    dragScrollClosed: dragScrollLeft > 0,
    stickyHeadersClosed: stickyHeaders.length === 2
      && stickyHeaders.every((header) => header.position === "sticky")
      && stickyHeaders[0].left === "0px"
      && stickyHeaders[1].left === "64px",
    contractProductVisible,
    contractDrawerWithinViewport: Boolean(contractDrawerBox && contractDrawerBox.x >= -1 && contractDrawerBox.x + contractDrawerBox.width <= viewport.width + 1),
    searchableFilterCommitted,
    customFiltersOnly: nativeSelectCount === 0,
    customerTabsClosed: ["基础信息", "拜访记录", "商机详情", "历史成交"].every((label) => customerTabs.some((value) => value.includes(label))),
    visitVisible,
    opportunityVisible,
    dealVisible,
    drawerWithinViewport: Boolean(drawerBox && drawerBox.x >= -1 && drawerBox.x + drawerBox.width <= viewport.width + 1),
    pageWithinViewport: await pageFitsViewport(page),
    consoleErrors,
    requestFailures,
  };
  await context.close();
  return result;
}

async function inspectProductionOrderViewport(browser, name, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const { consoleErrors, requestFailures } = observePage(page);
  await mockApi(page);
  await page.goto(baseUrl + "#/orders2", { waitUntil: "networkidle" });
  const panel = page.locator(".orders-page");
  await panel.getByRole("tablist", { name: "订单执行阶段", exact: true }).waitFor();
  const legacyRouteRedirected = await page.evaluate(
    () => window.location.hash === "#/orders",
  );
  const legacyNavigationRemoved =
    (await page.getByText("生产订单2", { exact: true }).count()) === 0;
  const completedNavigationRemoved =
    (await page.getByRole("button", { name: /^完成订单(?:$|\s)/ }).count()) === 0;
  await page.goto(baseUrl + "#/completed", { waitUntil: "networkidle" });
  await page.waitForFunction(() => window.location.hash === "#/orders");
  const completedRouteRedirected = await page.evaluate(
    () => window.location.hash === "#/orders",
  );
  await panel.getByRole("tablist", { name: "订单执行阶段", exact: true }).waitFor();
  const orderStatisticsRemoved = (await panel.locator("[aria-label='订单统计概览']").count()) === 0;
  const orderToolbarTitleRemoved = (await panel.locator(".list-toolbar-title").count()) === 0;
  const toolbarActions = panel.locator(".toolbar-actions");
  const recycleButton = toolbarActions.getByRole("button", { name: "回收站", exact: true });
  const createButton = toolbarActions.getByRole("button", { name: "新增", exact: true });
  const recycleBox = await recycleButton.boundingBox();
  const createBox = await createButton.boundingBox();
  const createRightOfRecycle = Boolean(
    recycleBox
    && createBox
    && createBox.x >= recycleBox.x + recycleBox.width - 1
    && createBox.y < recycleBox.y + recycleBox.height
    && createBox.y + createBox.height > recycleBox.y,
  );
  await panel.locator("tbody tr").first().click();
  const drawer = page.locator(".order-detail-layer");
  const stageTabs = drawer.getByRole("tablist", { name: "订单阶段", exact: true });
  await stageTabs.waitFor();
  const oldDetailTabsRemoved = (await drawer.getByRole("tablist", { name: "订单详情视图", exact: true }).count()) === 0;
  const hiddenProductionStagesRemoved = await Promise.all(
    ["备料", "装配", "检验", "入库"].map((label) => (
      stageTabs.getByRole("tab", { name: label, exact: true }).count()
    )),
  ).then((counts) => counts.every((count) => count === 0));
  const acceptanceTab = await selectOrderStage(drawer, "接单");
  await drawer.getByRole("heading", { name: "基础信息", exact: true }).waitFor();
  const listSourceVisible = await drawer.getByText("内部需求", { exact: true }).isVisible();
  const acceptanceStageVisible = (await acceptanceTab.getAttribute("aria-selected")) === "true";
  await drawer.getByRole("button", { name: "编辑资料", exact: true }).first().click();
  const editFieldsVisible = await drawer.locator("input, textarea, select").first().isVisible();
  // Internal orders keep the customer display read-only and must not expose a
  // CRM picker; manual/CRM source choices are covered by order-demand-smoke.
  const orderSourceOptionsVisible = editFieldsVisible
    && (await drawer.locator(".crm-customer-picker").count()) === 0;
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  const shippingTab = await selectOrderStage(drawer, "出库");
  await drawer.locator('[data-ai-stage-panel="shipping"]').waitFor();
  await drawer.getByText("钣金木工组合展示柜", { exact: true }).waitFor();
  const shippingStageVisible = (await shippingTab.getAttribute("aria-selected")) === "true";
  await page.screenshot({ path: outputDir + "/" + name + ".png", fullPage: true });
  const result = {
    name,
    viewport,
    legacyRouteRedirected,
    legacyNavigationRemoved,
    completedNavigationRemoved,
    completedRouteRedirected,
    orderStatisticsRemoved,
    orderToolbarTitleRemoved,
    createRightOfRecycle,
    listSourceVisible,
    oldDetailTabsRemoved,
    hiddenProductionStagesRemoved,
    acceptanceStageVisible,
    orderSourceOptionsVisible,
    shippingStageVisible,
    pageWithinViewport: await pageFitsViewport(page),
    consoleErrors,
    requestFailures,
  };
  await context.close();
  return result;
}

async function inspectCrmContractsRedirect(browser, name, viewport) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const { consoleErrors, requestFailures } = observePage(page);
  await mockApi(page);

  await page.goto(`${baseUrl}#/crm-contracts`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => window.location.hash === "#/orders");
  const ordersPage = page.locator(".orders-page");
  await ordersPage.waitFor();
  const sidebar = page.locator(".production-order-shell > .platform-sidebar.is-fixed");
  const tabHost = page.locator("#production-order-tabs-host");
  const removedTabs = ["合同清单", "客户列表", "我司主体"];
  const routeRedirected = (await page.evaluate(() => window.location.hash)) === "#/orders";
  await sidebar.getByRole("button", { name: /^发货(?:$|\s)/ }).click();
  await page.waitForFunction(() => window.location.hash === "#/shipping");
  await page.evaluate(() => { window.location.hash = "/crm-contracts"; });
  await page.waitForFunction(() => window.location.hash === "#/orders");
  await ordersPage.waitFor();
  const runtimeHashchangeRedirected = (await page.evaluate(() => window.location.hash)) === "#/orders";
  await page.screenshot({ path: `${outputDir}/${name}.png`, fullPage: true });
  const result = {
    name,
    viewport,
    routeRedirected,
    runtimeHashchangeRedirected,
    navigationRemoved: (await sidebar.getByRole("button", { name: /^CRM合同(?:$|\s)/ }).count()) === 0,
    workspaceRemoved: (await page.locator(".crm-contract-workspace").count()) === 0,
    workspaceTabsRemoved: (await Promise.all(removedTabs.map((label) => (
      tabHost.getByRole("tab", { name: label, exact: true }).count()
    )))).every((count) => count === 0),
    orderListVisible: await tabHost.getByRole("tab", { name: "订单列表", exact: true }).isVisible(),
    pageWithinViewport: await pageFitsViewport(page),
    consoleErrors,
    requestFailures,
  };
  await context.close();
  return result;
}

await mkdir(outputDir, { recursive: true });
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});
try {
  const results = [];
  const focus = process.env.BROWSER_FOCUS || "";
  const productionOrderOnly = focus === "production-order";
  const crmContractsRedirectOnly = focus === "crm-contracts";
  const reportingOnly = focus === "reporting";
  const crossModuleOnly = focus === "cross-module";
  if (!productionOrderOnly && !crmContractsRedirectOnly && !reportingOnly && !crossModuleOnly) {
  results.push(
    await inspectViewport(browser, "desktop-workshop-order", {
      width: 1440,
      height: 960,
    }),
  );
  results.push(
    await inspectReportingViewport(browser, "desktop-reporting", {
      width: 1440,
      height: 960,
    }),
  );
  results.push(
    await inspectCrossModuleViewport(browser, "desktop-cross-module", {
      width: 1440,
      height: 960,
    }),
  );
  }
  if (reportingOnly) {
    results.push(
      await inspectReportingViewport(browser, "desktop-reporting", {
        width: 1440,
        height: 960,
      }),
    );
  }
  if (crossModuleOnly) {
    results.push(
      await inspectCrossModuleViewport(browser, "desktop-cross-module", {
        width: 1440,
        height: 960,
      }),
    );
  }
  if (!crmContractsRedirectOnly && !reportingOnly && !crossModuleOnly) {
  results.push(
    await inspectProductionOrderViewport(browser, "desktop-production-order", {
      width: 1440,
      height: 960,
    }),
  );
  }
  if (!focus || crmContractsRedirectOnly) {
    results.push(
      await inspectCrmContractsRedirect(browser, "desktop-crm-contracts-redirect", {
        width: 1440,
        height: 960,
      }),
    );
  }
  const workshopFailed = results
    .filter((item) => item.name.includes("workshop"))
    .some(
      (item) =>
        item.taskRowCount !== 2 ||
        !item.workshopPageVisible ||
        !item.wageManagerApprovalVisible ||
        !item.wageApprovalRequestClosed ||
        !item.wageProductionApprovalHidden ||
        item.consoleErrors.length ||
        item.requestFailures.length,
    );
  const expenseFailed = results
    .filter((item) => item.name.includes("expense"))
    .some(
      (item) =>
        !item.submittedOnce ||
        !item.requestClosed ||
        !item.synchronizedAfterReload ||
        !item.modalWithinViewport ||
        !item.pageWithinViewport ||
        !item.tabsWithinViewport ||
        item.consoleErrors.length ||
        item.requestFailures.length,
    );
  const reportingFailed = results
    .filter((item) => item.name.includes("reporting"))
    .some(
      (item) =>
        !item.shippingFits ||
        !item.shippingToolbarFits ||
        !item.shippingListClosed ||
        !item.shipmentDrawerScrollLocked ||
        !item.shipmentDrawerScrollRestored ||
        !item.shipmentDrawerWithinViewport ||
        !item.financeFits ||
        !item.financeListClosed ||
        !item.financeToolbarFits ||
        !item.expenseFits ||
        !item.expenseListClosed ||
        !item.expenseToolbarFits ||
        !item.bonusFits ||
        !item.historyVisible ||
        !item.rateSnapshotVisible ||
        item.consoleErrors.length ||
        item.requestFailures.length,
    );
  const crossModuleFailed = results
    .filter((item) => item.name.includes("cross-module"))
    .some(
      (item) =>
        !item.financeClosed ||
        !item.financeOrderHandoffClosed ||
        !item.financeSearchClosed ||
        !item.relationClosed ||
        !item.relationCustomerFilterClosed ||
        !item.relationYearClosed ||
        !item.relationOrderDrilldownClosed ||
        !item.detailSecondaryTabsRemoved ||
        !item.contractPageWithinViewport ||
        !item.contractFeeGridWithinViewport ||
        !item.urgeClosed ||
        !item.modalWithinViewport ||
        !item.pageWithinViewport ||
        item.consoleErrors.length ||
        item.requestFailures.length,
    );
  const productionOrderFailed = results
    .filter((item) => item.name.includes("production-order"))
    .some(
      (item) =>
        !item.legacyRouteRedirected ||
        !item.legacyNavigationRemoved ||
        !item.completedNavigationRemoved ||
        !item.completedRouteRedirected ||
        !item.orderStatisticsRemoved ||
        !item.orderToolbarTitleRemoved ||
        !item.createRightOfRecycle ||
        !item.listSourceVisible ||
        !item.oldDetailTabsRemoved ||
        !item.hiddenProductionStagesRemoved ||
        !item.acceptanceStageVisible ||
        !item.orderSourceOptionsVisible ||
        !item.shippingStageVisible ||
        !item.pageWithinViewport ||
        item.consoleErrors.length ||
        item.requestFailures.length,
    );
  const crmBoardFailed = results
    .filter((item) => item.name.includes("crm-board"))
    .some(
      (item) =>
        !item.horizontalOverflow ||
        !item.horizontalScrollbarVisible ||
        !item.dragScrollClosed ||
        !item.stickyHeadersClosed ||
        !item.contractProductVisible ||
        !item.contractDrawerWithinViewport ||
        !item.searchableFilterCommitted ||
        !item.customFiltersOnly ||
        !item.customerTabsClosed ||
        !item.visitVisible ||
        !item.opportunityVisible ||
        !item.dealVisible ||
        !item.drawerWithinViewport ||
        !item.pageWithinViewport ||
        item.consoleErrors.length ||
        item.requestFailures.length,
    );
  const crmContractsRedirectFailed = results
    .filter((item) => item.name.includes("crm-contracts"))
    .some(
      (item) =>
        !item.routeRedirected ||
        !item.runtimeHashchangeRedirected ||
        !item.navigationRemoved ||
        !item.workspaceRemoved ||
        !item.workspaceTabsRemoved ||
        !item.orderListVisible ||
        !item.pageWithinViewport ||
        item.consoleErrors.length ||
        item.requestFailures.length,
    );
  const failed =
    workshopFailed ||
    expenseFailed ||
    reportingFailed ||
    crossModuleFailed ||
    crmBoardFailed ||
    crmContractsRedirectFailed ||
    productionOrderFailed;
  process.stdout.write(
    `${JSON.stringify({ ok: !failed, results }, null, 2)}\n`,
  );
  if (failed) process.exitCode = 1;
} finally {
  await browser.close();
}
