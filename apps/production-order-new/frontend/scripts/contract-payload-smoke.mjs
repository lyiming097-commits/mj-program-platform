import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks, smokeData } from "./production-order-smoke-mocks.mjs";
import { validateOrderSaveDraft } from "../src/components/crm-parity/crm-contract-validation.js";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const viewport = { width: 1440, height: 900 };
const screenshotPath = process.env.CONTRACT_PAYLOAD_SCREENSHOT || "/tmp/production-order-contract-warranty-1440x900.png";

const qualityText = "产品按双方确认的技术参数验收。自验收合格之日起质保三年，首年上门服务，后两年寄修。";
const paymentText = "合同生效后支付20%，设备到场支付50%，验收后支付25%，剩余5%一年后支付。";

const company = Object.freeze({
  id: "CRM-COMPANY-PAYLOAD",
  companyName: "迈杰载荷验收主体有限公司",
  fullName: "迈杰载荷验收主体有限公司",
  taxNumber: "91330100PAYLOAD001",
  bankName: "载荷验收银行",
  bankAccount: "6222000000008001",
  address: "不应进入主体快照的地址",
  phone: "0571-88008001",
});

const customer = Object.freeze({
  id: "CRM-CUSTOMER-PAYLOAD",
  customerId: "CRM-CUSTOMER-PAYLOAD",
  name: "载荷验收客户",
  shortName: "载荷客户",
  fullName: "载荷验收客户有限公司",
  taxNumber: "91330100PAYLOAD002",
  bankName: "客户载荷验收银行",
  bankAccount: "6222000000008002",
  businessAddress: "不应进入工商快照的客户地址",
  businessPhone: "0571-88008002",
  address: "不应进入工商快照的兼容地址",
  phone: "0571-88008003",
  owner: "载荷验收业务员",
  canEdit: true,
});

const updatedCustomerBusinessInfo = Object.freeze({
  fullName: "载荷验收客户股份有限公司",
  taxNumber: customer.taxNumber,
  bankName: customer.bankName,
  bankAccount: customer.bankAccount,
});

const attachment = Object.freeze({
  id: "ATTACHMENT-PAYLOAD-001",
  name: "载荷验收合同.pdf",
  path: "/mock/载荷验收合同.pdf",
  size: 2048,
});

const legacyProduct = Object.freeze({
  id: "CONTRACT-LINE-PAYLOAD-001",
  productId: "PRODUCT-PAYLOAD-001",
  kingdeeCode: "KD-PAYLOAD-001",
  productCode: "LEGACY-DUPLICATE-CODE",
  productName: "载荷验收产品",
  specModel: "PAYLOAD-SPEC-OLD",
  brandModel: "载荷品牌",
  unit: "套",
  salePrice: 1200,
  factoryPrice: 700,
  quantity: 2,
  taxRate: 13,
  productType: "标准产品",
  description: "不应保留的重复产品说明",
  remark: "原产品备注",
  volume: 9,
  weight: 99,
  transportKmPrice: 8,
  unloadUnitPrice: 7,
  stairsUnitPrice: 6,
  installUnitPrice: 5,
  debugUnitPrice: 4,
  standardLeadDays: 25,
  custom: {
    size: "旧尺寸",
    color: "旧颜色",
    function: "旧功能",
    packaging: "旧包装",
    logo: "旧标识",
    notes: "旧定制说明",
  },
});

const fixedFees = ["运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用"].map((name, index) => ({
  key: ["transport", "unloading", "upstairs", "installation", "onsiteDebug"][index],
  name,
  payer: "客户承担",
  budget: "",
  note: "",
}));

const contract = {
  id: "CRM-CONTRACT-PAYLOAD-001",
  contractId: "CRM-CONTRACT-PAYLOAD-001",
  opportunityId: "",
  contractSource: "直接新增",
  name: "销售订单载荷专项验收",
  customerId: customer.id,
  customerName: customer.name,
  customerFullName: customer.fullName,
  customerBusinessInfo: { ...customer },
  customerProvince: "浙江省",
  customerCity: "杭州市",
  dealerCustomerId: "",
  dealerCustomerName: "不应显示的旧经销商快照",
  contractNo: "HT-PAYLOAD-001",
  contractType: "标准合同",
  signingCompany: company.companyName,
  sellerName: company.companyName,
  companyEntityId: company.id,
  companyBusinessInfo: { ...company },
  buyerName: customer.fullName,
  signingDate: "2099-01-01",
  contractAmount: 2400,
  projectTotalAmount: 999999,
  productCount: 1,
  owner: customer.owner,
  ownerUserId: "payload-sales",
  businessUserName: "载荷验收商务",
  businessUserId: "payload-business",
  contractWorkflowStage: "合同",
  contractLocked: false,
  splitLocked: false,
  status: "待签订",
  canEdit: true,
  products: [{ ...legacyProduct }],
  contractAttachment: [{ ...attachment }],
  auxiliaryExpenses: fixedFees.map((fee) => ({ ...fee })),
  splitProductLines: [],
  contractDetails: {
    projectInfo: { ...smokeData.crmProject, version: 1, customerId: customer.id, customerName: customer.name },
    contractNo: "HT-PAYLOAD-001",
    buyerType: "终端用户",
    buyerSourceId: customer.id,
    buyerName: customer.fullName,
    buyerBusinessInfo: { ...customer },
    sellerBusinessInfo: { ...company },
    warrantyStatus: "有",
    warrantyYears: 2,
    productLines: [{ ...legacyProduct }],
    amountUppercase: "人民币贰仟肆佰元整",
    amountUppercaseReviewed: true,
    templateMode: "modified",
    sectionOverrides: {},
    attachments: [{ ...attachment }],
    splitProductLines: [{ id: "LEGACY-SPLIT-IN-CONTRACT-DETAILS" }],
    payment: {
      mode: "standard",
      advancePercent: 30,
      advanceAmount: 720,
      beforeShipmentAmount: 1680,
      manualTerm: "不应在标准比例模式生效",
    },
    delivery: {
      date: "2099-02-01",
      standardLeadDays: 25,
      leadTimeText: "原交货说明",
      packageRequirement: "原包装要求",
      transportRequirement: "原运输要求",
      address: "原收货地址",
      consignee: "旧收货人",
      phone: "13800000000",
      logisticsMethod: "不应保留的物流方式",
    },
    clauses: {
      quality: "质量条款",
      warranty: "质保条款",
      inspection: "验收条款",
      custodySignoff: "签收条款",
      ownershipTransfer: "物权条款",
      breach: "违约条款",
      forceMajeure: "不应重复保存的不可抗力条款",
      dispute: "争议条款",
      other: "其他条款",
    },
    finance: {
      invoices: [{ id: "LEGACY-INVOICE" }],
      payments: [{ id: "LEGACY-PAYMENT" }],
    },
    internal: {
      reviewNote: "原内部补充说明",
      otherNote: "原其他说明",
      grossProfit: 1000,
      grossMargin: 0.4,
    },
  },
  updatedAt: "2099-01-01T09:00:00+08:00",
};

const deliveryValues = Object.freeze({
  date: "",
  standardLeadDays: "",
  leadTimeText: "发货日期：客户进行预付款后45天内完成发货。",
  address: "杭州市载荷验收路 45 号；收货人：测试员；电话：13900000045",
  packageRequirement: "防潮木箱包装并逐箱编号",
  transportRequirement: "专车运输，禁止倒置",
});
const internalValues = Object.freeze({
  reviewNote: "仅供内部履约复核",
  otherNote: "客户要求随货提供清单",
});
const productValues = Object.freeze({
  productName: "载荷验收产品（已编辑）",
  specModel: "PAYLOAD-SPEC-NEW",
  unit: "台",
  quantity: 3,
  salePrice: 1350.5,
  taxRate: 9,
  brandModel: "载荷新品牌",
  remark: "只保留这一条产品备注",
});

const writes = [];
const customerWrites = [];
let persistedCustomer = { ...customer };
const problems = [];

const blankContractNumberValidation = validateOrderSaveDraft({
  ...structuredClone(contract),
  contractNo: "",
  contractDetails: {
    ...structuredClone(contract.contractDetails),
    contractNo: "",
  },
});
assert.equal(
  blankContractNumberValidation.keys.has("contractNo"),
  false,
  "order locking does not require later contract entry",
);
assert.equal(
  blankContractNumberValidation.labels.includes("合同编号"),
  false,
  "order entry validation must exclude contract number",
);

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const page = await browser.newPage({ viewport });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await installCanonicalContractMocks(page);

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));
  page.on("response", (response) => {
    if (response.status() >= 400) problems.push(`response: ${response.status()} ${response.url()}`);
  });

  await page.goto(orderUrl(), { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const orderPage = page.locator('[data-crm-parity-page="orders"]');
  await orderPage.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  await orderPage.getByRole("row", { name: `打开订单 ${contract.name} 详情`, exact: true }).click();

  const drawer = page.getByRole("dialog", { name: contract.name, exact: true });
  await drawer.waitFor();
  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  const basicPanel = drawer.locator('[data-ai-contract-workspace-panel="basic"]');
  await basicPanel.waitFor();

  assert.equal(await basicPanel.getByText("内部毛利", { exact: true }).count(), 0, "internal margin must not return to the sales form");

  assert.equal(await drawer.getByRole("tablist", { name: "合同信息页签", exact: true }).count(), 0);
  assert.equal(await drawer.locator('[data-ai-contract-workspace-panel="attachments"]').count(), 0, "contract information belongs to the later contract entry stage");

  await basicPanel.getByRole("button", { name: "编辑签订单位工商信息", exact: true }).click();
  const buyerBusinessSection = page.getByRole("dialog", { name: "编辑签订单位工商信息", exact: true });
  const buyerFullName = buyerBusinessSection.locator('[data-field="buyerBusinessInfo.fullName"] input');
  assert.equal(await buyerFullName.count(), 1, "buyer legal name must expose one editor after choosing edit");
  await buyerFullName.fill(updatedCustomerBusinessInfo.fullName);
  const customerWriteRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "POST"
      && url.pathname.endsWith(`/crm-parity/customers/${customer.id}`);
  });
  await buyerBusinessSection.getByRole("button", { name: "保存工商信息", exact: true }).click();
  await customerWriteRequest;
  await buyerBusinessSection.waitFor({ state: "detached" });
  await basicPanel.getByRole("region", { name: "签订单位工商信息", exact: true }).getByText(updatedCustomerBusinessInfo.fullName, { exact: true }).waitFor();
  assert.equal(customerWrites.length, 1, "editing buyer business information must save the CRM customer exactly once");
  assert.equal(customerWrites[0].businessInfoOnly, true, "the CRM mutation must remain restricted to business information");
  assert.equal(customerWrites[0].fullName, updatedCustomerBusinessInfo.fullName);
  assert.equal(persistedCustomer.name, customer.name, "saving the legal name must not overwrite the CRM display name");
  assert.equal(persistedCustomer.shortName, customer.shortName, "saving the legal name must not overwrite the CRM short name");

  const uppercaseAmountLabel = basicPanel.getByText("产品合计（大写）：", { exact: true });
  assert.equal(await uppercaseAmountLabel.count(), 1, "the automatically calculated uppercase amount must remain visible");
  const uppercaseAmountRow = uppercaseAmountLabel.locator("..");
  assert.equal(
    await uppercaseAmountRow.locator("input, textarea, [contenteditable='true']").count(),
    0,
    "the uppercase contract amount must be display-only",
  );
  const uppercaseAmountBeforeProductEdit = (await uppercaseAmountRow.textContent())?.trim();

  await fillField(basicPanel, "发货日期", deliveryValues.leadTimeText);
  await fillField(basicPanel, "收货地址和收货人信息", deliveryValues.address);
  await fillField(basicPanel, "包装要求", deliveryValues.packageRequirement);
  await fillField(basicPanel, "运输要求", deliveryValues.transportRequirement);

  const quality = basicPanel.getByRole("textbox", { name: "质量与质保约定", exact: true });
  assert.match(await quality.inputValue(), /质保2年/);
  assert.equal(await basicPanel.getByRole("group", { name: "是否质保", exact: true }).count(), 0);
  assert.equal(await drawer.getByRole("button", { name: "修改合同", exact: true }).count(), 0);
  await quality.fill(qualityText);
  await basicPanel.getByRole("textbox", { name: "付款约定", exact: true }).fill(paymentText);
  await quality.scrollIntoViewIfNeeded();
  await page.screenshot({ path: screenshotPath });
  await fillField(basicPanel, "内部补充说明", internalValues.reviewNote);
  await fillField(basicPanel, "其他说明", internalValues.otherNote);

  const productRow = basicPanel.locator('[data-field="productLines.0"]');
  await productRow.waitFor();
  const kingdeeCode = productRow.getByLabel("第 1 行金蝶代码", { exact: true });
  assert.equal(await kingdeeCode.inputValue(), legacyProduct.kingdeeCode);
  assert.equal(await kingdeeCode.getAttribute("readonly"), "", "Kingdee code must be readonly");
  assert.equal(await kingdeeCode.isDisabled(), false, "readonly Kingdee code must still be submitted and copyable");
  for (const [key, value] of Object.entries(productValues)) {
    const input = productRow.locator(`[data-field="productLines.0.${key}"] input`);
    await input.fill(String(value));
  }
  const uppercaseAmountAfterProductEdit = (await uppercaseAmountRow.textContent())?.trim();
  assert.notEqual(
    uppercaseAmountAfterProductEdit,
    uppercaseAmountBeforeProductEdit,
    "the display-only uppercase amount must follow the edited product total automatically",
  );
  assert.match(uppercaseAmountAfterProductEdit || "", /产品合计（大写）：.+元/, "the automatic uppercase amount must render readable Chinese currency text");

  const writeRequest = page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "PUT"
      && url.pathname.endsWith(`/crm-parity/contracts/${contract.id}`);
  });
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  const payload = (await writeRequest).postDataJSON();
  await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();

  assert.equal(writes.length, 1, "one save click must produce exactly one canonical contract write");
  assert.deepEqual(payload, writes[0]);
  assertCanonicalPayload(payload);
  assert.equal(contract.customerName, customer.name, "the saved order must keep the original customer short display name");
  assert.equal(contract.customerFullName, updatedCustomerBusinessInfo.fullName, "the saved order must expose the updated legal customer name");
  assert.deepEqual(contract.customerBusinessInfo, updatedCustomerBusinessInfo, "the saved order must expose the updated customer business snapshot");
  const savedOrderRow = orderPage.getByRole("row", { name: `打开订单 ${contract.name} 详情`, exact: true });
  await savedOrderRow.getByText(contract.buyerName, { exact: true }).waitFor();
  assert.equal(
    await savedOrderRow.getByText(customer.name, { exact: true }).count(),
    0,
    "the order list must not display the compatible customerName field",
  );
  assert.equal(
    await savedOrderRow.getByText(contract.dealerCustomerName, { exact: true }).count(),
    0,
    "the order list must not display the legacy dealer customer name",
  );
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({
    ok: true,
    endpoint: `/crm-parity/contracts/${contract.id}`,
    deliveryFields: Object.keys(deliveryValues),
    internalFields: Object.keys(internalValues),
    productFields: Object.keys(payload.productLines[0]),
    removedNestedFields: retiredContractDetailKeys(),
  }));
} finally {
  await browser.close();
}

async function fillField(root, label, value, { commit = false } = {}) {
  const control = root.getByLabel(label, { exact: true });
  assert.equal(await control.count(), 1, `${label} must expose exactly one editable control`);
  await control.fill(value);
  if (commit) await control.press("Tab");
}

function assertCanonicalPayload(payload) {
  assert.equal(payload.opportunityId, "", "a direct sales order must remain independent from CRM opportunities");
  assert.equal(payload.projectName, contract.name);
  assert.equal(Object.hasOwn(payload, "contractNo"), false);
  assert.equal(Object.hasOwn(payload, "contractType"), false);
  assert.equal(payload.customerId, customer.id, "the CRM customer reference must remain available as a compatibility field");
  assert.equal(payload.customerName, customer.name, "the order payload must preserve the customer short display name");
  assert.equal(Object.hasOwn(payload, "dealerCustomerName"), false, "the order payload must not submit the retired dealer name");
  assert.equal(Object.hasOwn(payload, "crmCustomerSnapshot"), false, "raw CRM customer snapshots must remain server-owned");
  assert.equal(Object.hasOwn(payload, "crmOpportunitySnapshot"), false, "raw CRM opportunity snapshots must remain server-owned");
  assert.equal(payload.buyerName, updatedCustomerBusinessInfo.fullName, "the buyer legal name must follow the saved CRM business information");
  assert.deepEqual(payload.customerBusinessInfo, updatedCustomerBusinessInfo, "the order payload must carry the updated customer business snapshot");
  assert.deepEqual(payload.contractDetails?.buyerBusinessInfo, updatedCustomerBusinessInfo, "the buyer snapshot must follow the same updated legal information");
  assert.equal(payload.companyEntityId, company.id);
  assert.equal(Object.hasOwn(payload, "contractAttachment"), false);

  for (const snapshot of [payload.customerBusinessInfo, payload.companyBusinessInfo, payload.contractDetails?.buyerBusinessInfo]) {
    for (const key of ["address", "phone", "businessAddress", "businessPhone"]) {
      assert.equal(Object.hasOwn(snapshot || {}, key), false, `${key} must not survive in a duplicate business-info snapshot`);
    }
  }
  for (const snapshot of [payload.customerBusinessInfo, payload.contractDetails?.buyerBusinessInfo]) {
    for (const key of ["name", "shortName", "customerName", "customerShortName"]) {
      assert.equal(Object.hasOwn(snapshot || {}, key), false, `${key} must not survive in the persisted customer JSON`);
    }
  }

  assert.deepEqual(payload.contractDetails?.delivery, deliveryValues, "the contract must persist only the six approved delivery fields");
  assert.deepEqual(payload.contractDetails?.internal, internalValues, "the two note fields must map to their canonical internal keys");
  assert.equal(payload.contractDetails?.buyerType, "终端用户", "buyer type is required to support terminal-customer and dealer buyers");
  assert.equal(payload.contractDetails?.buyerSourceId, customer.id, "the CRM buyer reference must remain canonical");
  assert.equal(payload.contractDetails?.sectionOverrides.section2, qualityText, "the quality and warranty text is the sole second-clause source");
  assert.equal(payload.contractDetails?.payment.mode, "manual");
  assert.equal(payload.contractDetails?.payment.manualTerm, paymentText, "product edits must preserve the payment text");
  assert.equal(payload.contractDetails?.warrantyStatus, "有");
  assert.equal(payload.contractDetails?.warrantyYears, 2, "legacy numeric metadata is retained without parsing new text");
  assert.equal(Object.hasOwn(payload.contractDetails || {}, "clauses"), false, "the generated contract clauses must never be duplicated in order details");

  for (const key of retiredContractDetailKeys()) {
    assert.equal(Object.hasOwn(payload.contractDetails || {}, key), false, `${key} must not be duplicated inside contractDetails`);
  }

  assert.equal(payload.productLines.length, 1);
  assert.deepEqual(payload.productLines[0], {
    id: legacyProduct.id,
    productId: legacyProduct.productId,
    kingdeeCode: legacyProduct.kingdeeCode,
    ...productValues,
  });
  for (const key of [
    "productCode", "description", "factoryPrice", "productType", "volume", "weight",
    "transportKmPrice", "unloadUnitPrice", "stairsUnitPrice", "installUnitPrice",
    "debugUnitPrice", "standardLeadDays", "custom",
  ]) {
    assert.equal(Object.hasOwn(payload.productLines[0], key), false, `${key} is not part of the canonical contract-product payload`);
  }
}

function retiredContractDetailKeys() {
  return [
    "contractNo",
    "buyerName",
    "sellerBusinessInfo",
    "productLines",
    "attachments",
    "splitProductLines",
    "amountUppercaseReviewed",
    "templateMode",
    "finance",
    "clauses",
  ];
}

async function installCanonicalContractMocks(page) {
  await page.route("**/api/feedback/task-summary", (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ ok: true, pendingCount: 0 }),
  }));
  await page.route("**/api/production-order-new/crm-parity/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const resource = url.pathname.split("/crm-parity/")[1] || "";
    const method = request.method();
    const respond = (body, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
    const paged = (items) => ({
      ok: true,
      items,
      total: items.length,
      page: 1,
      pageSize: 20,
      totalPages: 1,
    });

    if (resource === "permissions/current" && method === "GET") {
      return respond({ ok: true, canAccessCrm: true, canManageCrm: true, permission: "admin" });
    }
    if (resource === "contracts" && method === "GET") return respond({ ...paged([contract]), capabilities: { manualContractAmount: true, orderProjectInfo: true } });
    if (resource === `contracts/${contract.id}` && method === "GET") return respond({ ok: true, item: contract });
    if (resource === `contracts/${contract.id}` && method === "PUT") {
      const payload = request.postDataJSON() || {};
      writes.push(structuredClone(payload));
      Object.assign(contract, {
        opportunityId: payload.opportunityId || "",
        name: payload.projectName || "",
        customerId: payload.customerId || "",
        customerName: payload.customerName || "",
        customerFullName: payload.customerBusinessInfo?.fullName || contract.customerFullName || "",
        customerBusinessInfo: structuredClone(payload.customerBusinessInfo || {}),
        ownerUserId: payload.ownerUserId || "",
        owner: payload.owner || "",
        businessUserId: payload.businessUserId || "",
        businessUserName: payload.businessUserName || "",
        contractAmount: Number(payload.contractAmount || 0),
        contractNo: payload.contractNo || "",
        contractType: payload.contractType || "标准合同",
        sellerName: payload.sellerName || "",
        signingCompany: payload.sellerName || "",
        signingDate: payload.signingDate || "",
        buyerName: payload.buyerName || "",
        companyEntityId: payload.companyEntityId || "",
        companyBusinessInfo: structuredClone(payload.companyBusinessInfo || {}),
        products: structuredClone(payload.productLines || []),
        productCount: payload.productLines?.length || 0,
        contractAttachment: structuredClone(payload.contractAttachment || []),
        contractDetails: {
          ...structuredClone(payload.contractDetails || {}),
          contractNo: payload.contractNo || "",
          buyerName: payload.buyerName || "",
          sellerBusinessInfo: structuredClone(payload.companyBusinessInfo || {}),
          productLines: structuredClone(payload.productLines || []),
          attachments: structuredClone(payload.contractAttachment || []),
        },
        auxiliaryExpenses: structuredClone(payload.auxiliaryExpenses || []),
        updatedAt: "2099-01-01T09:01:00+08:00",
      });
      return respond({ ok: true, item: contract });
    }
    if (resource === "company-entities" && method === "GET") return respond({ ok: true, items: [company] });
    if (resource === "directory/employees" && method === "GET") {
      return respond({
        ok: true,
        items: [
          { userId: "payload-sales", name: customer.owner, departments: [] },
          { userId: "payload-business", name: "载荷验收商务", departments: [] },
        ],
      });
    }
    if (resource === "customers" && method === "GET") return respond({ ...paged([persistedCustomer]), filterOptions: {} });
    if (resource === `customers/${customer.id}` && method === "GET") return respond({ ok: true, item: persistedCustomer });
    if (resource === `customers/${customer.id}` && method === "POST") {
      const payload = request.postDataJSON() || {};
      customerWrites.push(structuredClone(payload));
      persistedCustomer = {
        ...persistedCustomer,
        fullName: String(payload.fullName || persistedCustomer.fullName || ""),
        taxNumber: String(payload.taxNumber || persistedCustomer.taxNumber || ""),
        bankName: String(payload.bankName || persistedCustomer.bankName || ""),
        bankAccount: String(payload.bankAccount || persistedCustomer.bankAccount || ""),
      };
      return respond({ ok: true, item: persistedCustomer });
    }
    if (resource === "dealers" && method === "GET") return respond({ ok: true, items: [] });
    if (resource === "products" && method === "GET") {
      return respond({ ...paged([legacyProduct]), categoriesA: [], categoriesB: [], productDomains: [] });
    }
    return respond({ ok: true, item: null, items: [], total: 0, page: 1, pageSize: 20, totalPages: 1 });
  });
}

function orderUrl() {
  const url = new URL(baseUrl);
  url.hash = "/orders";
  return url.toString();
}
