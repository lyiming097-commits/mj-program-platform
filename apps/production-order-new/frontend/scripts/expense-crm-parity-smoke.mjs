import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks, SMOKE_CUSTOMER, SMOKE_ORDER } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4185/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotPath = process.env.EXPENSE_SCREENSHOT_PATH || "";
const drawerScreenshotPath = process.env.EXPENSE_DRAWER_SCREENSHOT_PATH || "";
const createScreenshotPath = process.env.EXPENSE_CREATE_SCREENSHOT_PATH || "";
const createBottomScreenshotPath = process.env.EXPENSE_CREATE_BOTTOM_SCREENSHOT_PATH || "";
const viewportWidth = Number.parseInt(process.env.EXPENSE_VIEWPORT_WIDTH || "1440", 10);
const viewportHeight = Number.parseInt(process.env.EXPENSE_VIEWPORT_HEIGHT || "900", 10);
assert.ok(Number.isInteger(viewportWidth) && viewportWidth > 0, "EXPENSE_VIEWPORT_WIDTH must be a positive integer");
assert.ok(Number.isInteger(viewportHeight) && viewportHeight > 0, "EXPENSE_VIEWPORT_HEIGHT must be a positive integer");
const browser = await chromium.launch({ headless: true, executablePath });
const problems = [];
let expectedFailureConsoleBudget = 1;

const COMPANY = Object.freeze({
  id: "101",
  companyName: "迈杰教育科技有限公司",
  name: "迈杰教育科技有限公司",
  taxNumber: "91330100EXPENSE0001",
});
const CONTEXT_CONTRACT = Object.freeze({
  id: "CRM-CONTRACT-SMOKE-001",
  contractId: "CRM-CONTRACT-SMOKE-001",
  contractNo: SMOKE_ORDER.orderNo,
  name: SMOKE_ORDER.projectName,
  projectName: SMOKE_ORDER.projectName,
  customerId: SMOKE_CUSTOMER.id,
  customerName: SMOKE_CUSTOMER.name,
  companyEntityId: COMPANY.id,
  signingCompany: COMPANY.companyName,
  sellerName: COMPANY.companyName,
  owner: "自动化验收用户",
});
const SIMILAR_CONTRACT = Object.freeze({
  ...CONTEXT_CONTRACT,
  id: "CRM-CONTRACT-SMOKE-001-A",
  contractId: "CRM-CONTRACT-SMOKE-001-A",
  contractNo: `${SMOKE_ORDER.orderNo}-A`,
  name: "相似编号项目",
  projectName: "相似编号项目",
});

function makeContract(index) {
  const suffix = String(index).padStart(3, "0");
  return {
    ...CONTEXT_CONTRACT,
    id: `PAGED-CONTRACT-${suffix}`,
    contractId: `PAGED-CONTRACT-${suffix}`,
    contractNo: `PAGED-ORDER-${suffix}`,
    name: `分页合同项目 ${index}`,
    projectName: `分页合同项目 ${index}`,
  };
}

const TAIL_CONTRACT = Object.freeze(makeContract(101));
const contracts = [
  CONTEXT_CONTRACT,
  SIMILAR_CONTRACT,
  ...Array.from({ length: 98 }, (_, index) => makeContract(index + 2)),
  TAIL_CONTRACT,
];
const customers = [
  structuredClone(SMOKE_CUSTOMER),
  ...Array.from({ length: 199 }, (_, index) => {
    const number = index + 2;
    const suffix = String(number).padStart(3, "0");
    return {
      id: `PAGED-CUSTOMER-${suffix}`,
      customerId: `PAGED-CUSTOMER-${suffix}`,
      name: `分页客户 ${number}`,
      shortName: `分页客户 ${number}`,
      fullName: `分页客户 ${number}有限公司`,
      owner: "自动化验收用户",
    };
  }),
  {
    id: "PAGED-CUSTOMER-201",
    customerId: "PAGED-CUSTOMER-201",
    name: "分页尾部客户",
    shortName: "分页尾部客户",
    fullName: "分页尾部客户有限公司",
    owner: "自动化验收用户",
  },
];
const employees = [
  { userId: "smoke-user", id: "smoke-user", name: "自动化验收用户", departments: [{ name: "业务部" }] },
  ...Array.from({ length: 199 }, (_, index) => {
    const number = index + 2;
    const id = `PAGED-EMPLOYEE-${String(number).padStart(3, "0")}`;
    return { userId: id, id, name: `分页人员 ${number}`, departments: [{ name: "业务部" }] };
  }),
  { userId: "PAGED-EMPLOYEE-201", id: "PAGED-EMPLOYEE-201", name: "分页尾部人员", departments: [{ name: "业务部" }] },
];

function allocationFor(contract, amount) {
  if (!contract || amount <= 0) return [];
  return [{
    id: `ALLOCATION-${contract.id}`,
    allocationId: `ALLOCATION-${contract.id}`,
    targetLevel: "contract",
    targetId: contract.id,
    contractId: contract.id,
    contractNo: contract.contractNo,
    projectName: contract.name,
    amount,
  }];
}

function expenseRow(index, options = {}) {
  const {
    name = `分页费用 ${index}`,
    status = "待分摊",
    contract = null,
    totalAmount = 50,
  } = options;
  const allocatedAmount = status === "待分摊" ? 0 : status === "分摊中" ? 20 : totalAmount;
  const id = `PAGED-EXPENSE-${String(index).padStart(3, "0")}`;
  return {
    id,
    expenseId: id,
    name,
    expenseType: "运输费",
    expenseDate: "2099-01-01",
    companyEntityId: COMPANY.id,
    companyName: COMPANY.companyName,
    totalAmount,
    allocatedAmount,
    remainingAmount: Math.max(0, totalAmount - allocatedAmount),
    status,
    createdByName: "自动化验收用户",
    createdAt: "2099-01-01T09:00:00+08:00",
    updatedAt: "2099-01-01T09:00:00+08:00",
    note: "自动化费用",
    canEdit: true,
    attachments: [],
    allocations: allocationFor(contract, allocatedAmount),
  };
}

const contextExpense = expenseRow(1, {
  name: "自动化运输费用",
  status: "已归集",
  contract: CONTEXT_CONTRACT,
  totalAmount: 20,
});
contextExpense.attachments = [{
  id: "ATT-EXISTING-001",
  name: "历史费用凭证.pdf",
  size: 2048,
  url: "/api/production-order-new/crm-parity/expense-records/PAGED-EXPENSE-001/attachments/ATT-EXISTING-001",
}];
const similarExpense = expenseRow(300, {
  name: "相似订单费用",
  status: "已归集",
  contract: SIMILAR_CONTRACT,
  totalAmount: 20,
});
const tailExpense = expenseRow(301, { name: "分页尾部费用", status: "分摊中", contract: TAIL_CONTRACT });
const initialExpenseRows = [
  contextExpense,
  similarExpense,
  ...Array.from({ length: 298 }, (_, index) => expenseRow(index + 2, {
    status: ["待分摊", "分摊中", "已归集"][index % 3],
    contract: contracts[(index % (contracts.length - 2)) + 2],
  })),
  tailExpense,
];
const DRAWER_ONLY_EXPENSE_ID = "DRAWER-ONLY-EXPENSE-001";
const DRAWER_ONLY_LIST_REVISION = "2099-04-01T09:00:00+08:00";
const DRAWER_ONLY_DETAIL_REVISION = "2099-04-02T10:30:00+08:00";
const drawerOnlyListExpense = Object.freeze({
  ...expenseRow(401, {
    name: "订单详情列表快照费用",
    status: "已归集",
    contract: CONTEXT_CONTRACT,
    totalAmount: 30,
  }),
  id: DRAWER_ONLY_EXPENSE_ID,
  expenseId: DRAWER_ONLY_EXPENSE_ID,
  expenseDate: "2099-04-01",
  note: "列表快照说明",
  updatedAt: DRAWER_ONLY_LIST_REVISION,
  revision: "list-revision-1",
});
const drawerOnlyDetailExpense = Object.freeze({
  ...structuredClone(drawerOnlyListExpense),
  name: "订单详情最新费用",
  expenseType: "服务费",
  expenseDate: "2099-04-02",
  totalAmount: 64.25,
  allocatedAmount: 64.25,
  remainingAmount: 0,
  note: "单条详情接口最新说明",
  updatedAt: DRAWER_ONLY_DETAIL_REVISION,
  revision: "detail-revision-2",
  allocations: allocationFor(CONTEXT_CONTRACT, 64.25),
});

function paged(items, url) {
  const page = Number(url.searchParams.get("page") || 1);
  const pageSize = Number(url.searchParams.get("pageSize") || url.searchParams.get("limit") || 20);
  const start = (page - 1) * pageSize;
  return {
    ok: true,
    items: structuredClone(items.slice(start, start + pageSize)),
    total: items.length,
    page,
    pageSize,
    totalPages: Math.max(1, Math.ceil(items.length / pageSize)),
  };
}

try {
  const page = await browser.newPage({ viewport: { width: viewportWidth, height: viewportHeight } });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  let expenseRows = structuredClone(initialExpenseRows);
  let createdPayload = null;
  let updatedPayload = null;
  let drawerOnlyUpdatedPayload = null;
  let deletedExpenseId = "";
  const attachmentUploads = [];
  const attachmentDeletes = [];
  const requestLog = [];
  let employeeDirectoryFailuresRemaining = 1;
  let attachmentUploadFailuresRemaining = 0;
  let expenseListFailuresRemaining = 0;
  const expenseListResponseOverrides = [];

  await page.route("**/api/production-order-new/crm-parity/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const resource = url.pathname.split("/crm-parity/")[1] || "";
    const method = request.method();
    requestLog.push({ resource, method, search: Object.fromEntries(url.searchParams) });
    const reply = (body, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

    if (resource === "permissions/current" && method === "GET") {
      return reply({ ok: true, canAccessCrm: true, canManageCrm: true, permission: "admin" });
    }
    if (resource === `contracts/${CONTEXT_CONTRACT.id}` && method === "GET") {
      return reply({ ok: true, item: structuredClone(CONTEXT_CONTRACT) });
    }
    if (resource === "contracts" && method === "GET") {
      const keyword = String(url.searchParams.get("q") || "").trim().toLowerCase();
      const matches = keyword
        ? contracts.filter((item) => [item.id, item.contractNo, item.name, item.customerName]
          .some((value) => String(value || "").toLowerCase().includes(keyword)))
        : contracts;
      return reply(paged(matches, url));
    }
    if (resource === "customers" && method === "GET") {
      const keyword = String(url.searchParams.get("q") || "").trim().toLowerCase();
      const matches = keyword
        ? customers.filter((item) => [item.id, item.name, item.shortName, item.fullName, item.owner]
          .some((value) => String(value || "").toLowerCase().includes(keyword)))
        : customers;
      return reply({ ...paged(matches, url), filterOptions: {} });
    }
    if (resource === "directory/employees" && method === "GET") {
      if (employeeDirectoryFailuresRemaining > 0) {
        employeeDirectoryFailuresRemaining -= 1;
        return reply({ ok: false, error: "业务员目录暂时不可用" }, 503);
      }
      return reply({ ok: true, items: structuredClone(employees), orgRevision: "expense-crm-parity-smoke" });
    }
    if (resource === "company-entities" && method === "GET") return reply({ ok: true, items: [COMPANY] });

    if (resource === "expense-records" && method === "GET") {
      if (expenseListFailuresRemaining > 0) {
        expenseListFailuresRemaining -= 1;
        return reply({ ok: false, error: "模拟费用列表暂时不可用" }, 503);
      }
      const responseOverride = expenseListResponseOverrides.shift();
      if (responseOverride) {
        const response = paged(responseOverride.items, url);
        if (responseOverride.delayMs) {
          await new Promise((resolve) => setTimeout(resolve, responseOverride.delayMs));
        }
        return reply(response);
      }
      const contractId = String(url.searchParams.get("contractId") || "");
      const orderNo = String(url.searchParams.get("orderNo") || "");
      const customerId = String(url.searchParams.get("customerId") || "");
      let matches = expenseRows;
      if (contractId || orderNo || customerId) {
        const contract = contracts.find((item) => (
          (!contractId || item.id === contractId)
          && (!orderNo || item.contractNo === orderNo)
          && (!customerId || item.customerId === customerId)
        ));
        matches = contract
          ? expenseRows.filter((item) => (item.allocations || []).some((entry) => (
            entry.targetLevel === "contract" && String(entry.targetId || entry.contractId) === contract.id
          )))
          : [];
      }
      return reply(paged(matches, url));
    }
    if (resource === "expense-records" && method === "POST") {
      createdPayload = request.postDataJSON() || {};
      const totalAmount = Number(createdPayload.totalAmount || 0);
      const allocatedAmount = (createdPayload.allocations || []).reduce((sum, item) => sum + Number(item.amount || 0), 0);
      const item = {
        ...expenseRow(302, { name: createdPayload.name, totalAmount }),
        ...structuredClone(createdPayload),
        id: "PAGED-EXPENSE-302",
        expenseId: "PAGED-EXPENSE-302",
        totalAmount,
        allocatedAmount,
        remainingAmount: Math.max(0, totalAmount - allocatedAmount),
        status: allocatedAmount <= 0 ? "待分摊" : allocatedAmount < totalAmount ? "分摊中" : "已归集",
        companyName: COMPANY.companyName,
        createdByName: "自动化验收用户",
        updatedAt: "2099-01-04T09:00:00+08:00",
        canEdit: true,
        attachments: [],
      };
      expenseRows.unshift(item);
      return reply({ ok: true, item }, 201);
    }

    const attachmentMatch = resource.match(/^expense-records\/([^/]+)\/attachments\/([^/]+)$/);
    if (attachmentMatch && method === "DELETE") {
      const expenseId = decodeURIComponent(attachmentMatch[1]);
      const attachmentId = decodeURIComponent(attachmentMatch[2]);
      attachmentDeletes.push({ expenseId, attachmentId });
      const owner = expenseRows.find((item) => item.id === expenseId);
      if (owner) owner.attachments = (owner.attachments || []).filter((item) => String(item.id) !== attachmentId);
      return reply({ ok: true });
    }
    const attachmentCollectionMatch = resource.match(/^expense-records\/([^/]+)\/attachments$/);
    if (attachmentCollectionMatch && method === "POST") {
      const expenseId = decodeURIComponent(attachmentCollectionMatch[1]);
      if (attachmentUploadFailuresRemaining > 0) {
        attachmentUploadFailuresRemaining -= 1;
        return reply({ ok: false, error: "模拟附件服务暂时不可用" }, 503);
      }
      attachmentUploads.push(expenseId);
      const multipartBody = request.postDataBuffer()?.toString("utf8") || "";
      const uploadedName = multipartBody.match(/filename="([^"]+)"/)?.[1] || "自动化费用凭证.pdf";
      const attachment = {
        id: `ATT-UPLOADED-${attachmentUploads.length}`,
        name: uploadedName,
        size: 26,
        url: `/api/production-order-new/crm-parity/expense-records/${expenseId}/attachments/ATT-UPLOADED-${attachmentUploads.length}`,
      };
      const owner = expenseRows.find((item) => item.id === expenseId);
      if (owner) owner.attachments = [...(owner.attachments || []), attachment];
      return reply({ ok: true, items: [attachment] }, 201);
    }

    const expenseMatch = resource.match(/^expense-records\/([^/]+)$/);
    if (expenseMatch && method === "GET") {
      const expenseId = decodeURIComponent(expenseMatch[1]);
      const item = expenseId === DRAWER_ONLY_EXPENSE_ID
        ? drawerOnlyDetailExpense
        : expenseRows.find((row) => String(row.id || row.expenseId) === expenseId) || null;
      return reply({ ok: true, item: structuredClone(item) });
    }
    if (expenseMatch && method === "PUT") {
      const expenseId = decodeURIComponent(expenseMatch[1]);
      updatedPayload = request.postDataJSON() || {};
      if (expenseId === DRAWER_ONLY_EXPENSE_ID) drawerOnlyUpdatedPayload = structuredClone(updatedPayload);
      const index = expenseRows.findIndex((item) => item.id === expenseId);
      assert.notEqual(index, -1, `expense update mock must find ${expenseId}`);
      const totalAmount = Number(updatedPayload.totalAmount || 0);
      const allocatedAmount = (updatedPayload.allocations || []).reduce((sum, item) => sum + Number(item.amount || 0), 0);
      expenseRows[index] = {
        ...expenseRows[index],
        ...structuredClone(updatedPayload),
        totalAmount,
        allocatedAmount,
        remainingAmount: Math.max(0, totalAmount - allocatedAmount),
        status: allocatedAmount <= 0 ? "待分摊" : allocatedAmount < totalAmount ? "分摊中" : "已归集",
        companyName: COMPANY.companyName,
        createdByName: "自动化验收用户",
        updatedAt: "2099-01-03T09:00:00+08:00",
        canEdit: true,
      };
      return reply({ ok: true, item: structuredClone(expenseRows[index]) });
    }
    if (expenseMatch && method === "DELETE") {
      const expenseId = decodeURIComponent(expenseMatch[1]);
      deletedExpenseId = expenseId;
      expenseRows = expenseRows.filter((item) => item.id !== expenseId);
      return reply({ ok: true });
    }
    return reply({ ok: true, items: [], total: 0, page: 1, pageSize: 20, totalPages: 1 });
  });

  page.on("console", (message) => {
    if (!["warning", "error"].includes(message.type())) return;
    if (expectedFailureConsoleBudget > 0 && message.text().includes("Failed to load resource")) {
      expectedFailureConsoleBudget -= 1;
      return;
    }
    problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  const scopedUrl = new URL(baseUrl);
  scopedUrl.searchParams.set("expense-order", SMOKE_ORDER.orderNo);
  scopedUrl.searchParams.set("expense-crm-customer", SMOKE_CUSTOMER.id);
  scopedUrl.hash = "/expense";
  await page.goto(scopedUrl.href, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.waitForFunction(() => window.location.hash === "#/expense");

  const host = page.locator("#production-order-tabs-host");
  assert.equal(await host.getByRole("tablist", { name: "费用归集状态" }).count(), 0, "expense tabs must not render in the shell host");
  assert.equal(await host.evaluate((element) => getComputedStyle(element).display), "none", "the unused shell tab row must stay hidden");

  const expensePage = page.locator('[data-crm-parity-page="expense"]');
  const statusTabs = expensePage.getByRole("tablist", { name: "费用归集状态", exact: true });
  await statusTabs.waitFor();
  for (const label of ["全部", "待分摊", "分摊中", "已归集"]) {
    assert.equal(await statusTabs.getByRole("tab", { name: new RegExp(`^${label}\\s+\\d+$`) }).count(), 1, `${label} status tab`);
  }
  const tabWidths = await statusTabs.getByRole("tab").evaluateAll((tabs) => tabs.map((tab) => tab.getBoundingClientRect().width));
  assert.ok(tabWidths.every((width) => Math.abs(width - 104) <= 1), `CRM status tab widths: ${tabWidths.join(", ")}`);
  const allStatusTab = statusTabs.getByRole("tab", { name: /^全部\s+\d+$/ });
  await allStatusTab.focus();
  await allStatusTab.press("End");
  const collectedStatusTab = statusTabs.getByRole("tab", { name: /^已归集\s+\d+$/ });
  assert.equal(await collectedStatusTab.getAttribute("aria-selected"), "true", "End must select the final expense status tab");
  assert.equal(await collectedStatusTab.getAttribute("tabindex"), "0", "the selected status tab must be the only tab stop");
  assert.equal(await collectedStatusTab.evaluate((element) => document.activeElement === element), true, "keyboard status navigation must move focus");
  await collectedStatusTab.press("Home");
  assert.equal(await allStatusTab.getAttribute("aria-selected"), "true", "Home must select the first expense status tab");
  await allStatusTab.press("ArrowLeft");
  assert.equal(await collectedStatusTab.getAttribute("aria-selected"), "true", "ArrowLeft must wrap across expense status tabs");
  await collectedStatusTab.press("ArrowRight");
  assert.equal(await allStatusTab.getAttribute("aria-selected"), "true", "ArrowRight must wrap across expense status tabs");
  assert.deepEqual(await statusTabs.getByRole("tab").evaluateAll((tabs) => tabs.map((tab) => tab.tabIndex)), [0, -1, -1, -1], "expense status tabs must use roving tabindex");

  const table = page.getByRole("table", { name: "费用记录列表", exact: true });
  await table.waitFor();
  await table.getByRole("row", { name: /自动化运输费用/ }).waitFor();
  assert.equal(await table.getByRole("row", { name: /相似订单费用/ }).count(), 0, "similar order numbers must not leak into an exact order scope");
  const scopedExpenseGets = requestLog.filter((entry) => entry.resource === "expense-records" && entry.method === "GET");
  assert.ok(scopedExpenseGets.length >= 1, "the scoped expense list must load");
  assert.ok(scopedExpenseGets.every((entry) => (
    entry.search.contractId === CONTEXT_CONTRACT.id
    && entry.search.orderNo === SMOKE_ORDER.orderNo
    && entry.search.customerId === SMOKE_CUSTOMER.id
    && !("q" in entry.search)
  )), "every scoped expense page must carry contractId, orderNo and customerId without using fuzzy q");
  assert.ok(requestLog.some((entry) => entry.resource === "contracts" && entry.method === "GET" && entry.search.q === SMOKE_ORDER.orderNo), "the order number must resolve to an exact CRM contract");

  const expenseSearch = page.getByRole("searchbox", { name: "搜索费用", exact: true });
  assert.equal(await expenseSearch.inputValue(), "", "order context must remain independent from free-text search");
  assert.equal(new URL(page.url()).searchParams.get("expense-order-no"), SMOKE_ORDER.orderNo);
  assert.equal(new URL(page.url()).searchParams.get("expense-crm-customer"), SMOKE_CUSTOMER.id);
  assert.equal(new URL(page.url()).searchParams.get("expense-order"), null, "the legacy order key must be normalized away");
  assert.equal(new URL(page.url()).searchParams.get("expense-q"), null);

  await page.getByRole("button", { name: "新增费用", exact: true }).click();
  let drawer = page.getByRole("dialog", { name: "新增费用", exact: true });
  await drawer.waitFor();
  assert.equal(await drawer.getByLabel("第1条分摊精度", { exact: true }).inputValue(), "合同", "scoped create must default to contract allocation");
  assert.match(await drawer.getByLabel("第1条分摊目标", { exact: true }).inputValue(), new RegExp(SMOKE_ORDER.orderNo), "scoped create must select the current contract");
  assert.equal(await drawer.getByLabel("我司主体", { exact: true }).inputValue(), COMPANY.companyName);
  assert.equal(await drawer.locator("select").count(), 0, "expense choices must use the scaffold searchable select instead of native selects");
  const expenseDate = drawer.getByLabel("费用日期", { exact: true });
  assert.equal(await expenseDate.getAttribute("type"), "date");
  const expenseDateDisplay = expenseDate.locator("xpath=..").locator(".crm-date-field__value");
  const visibleExpenseDate = String(await expenseDateDisplay.textContent()).trim();
  assert.match(visibleExpenseDate, /^\d{4}-\d{2}-\d{2}$/, "the visible expense date must use stable YYYY-MM-DD text");
  assert.equal(visibleExpenseDate, await expenseDate.inputValue(), "the visible ISO date must match the native date control value");
  assert.equal(await expenseDateDisplay.isVisible(), true, "the stable expense date text must remain visible above the native picker");
  const allocationLevelControl = drawer.getByLabel("第1条分摊精度", { exact: true }).locator("xpath=..");
  const allocationTargetControl = drawer.getByLabel("第1条分摊目标", { exact: true }).locator("xpath=..");
  const allocationControlBoxes = await Promise.all([
    allocationLevelControl.boundingBox(),
    allocationTargetControl.boundingBox(),
    drawer.getByRole("spinbutton", { name: "第1条分摊金额", exact: true }).boundingBox(),
    drawer.getByRole("button", { name: "删除第1条分摊", exact: true }).boundingBox(),
  ]);
  assert.ok(allocationControlBoxes.every(Boolean), "all scoped allocation controls must be measurable");
  assert.ok(
    allocationControlBoxes.every(box => Math.abs(box.height - allocationControlBoxes[0].height) <= 1),
    `allocation controls must have equal heights: ${allocationControlBoxes.map(box => box.height).join(", ")}`,
  );
  assert.ok(
    allocationControlBoxes.every(box => Math.abs(box.y - allocationControlBoxes[0].y) <= 1),
    `allocation controls must align on the same top edge: ${allocationControlBoxes.map(box => box.y).join(", ")}`,
  );
  const referenceWarning = drawer.getByRole("alert").filter({ hasText: "部分选项加载失败：业务员" });
  await referenceWarning.waitFor();
  assert.equal(await drawer.getByLabel("我司主体", { exact: true }).inputValue(), COMPANY.companyName, "a directory failure must not discard the company selection");
  assert.match(await drawer.getByLabel("第1条分摊目标", { exact: true }).inputValue(), new RegExp(SMOKE_ORDER.orderNo), "a directory failure must not discard the contract selection");
  await drawer.getByRole("button", { name: "重试", exact: true }).click();
  await referenceWarning.waitFor({ state: "detached" });
  const scopedDrawerClose = drawer.getByRole("button", { name: "关闭费用详情", exact: true });
  await drawer.getByRole("textbox", { name: "费用名称", exact: true }).fill("未保存费用焦点验收");
  await scopedDrawerClose.click();
  let discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  const continueEditing = discardDialog.getByRole("button", { name: "继续编辑", exact: true });
  const confirmDiscard = discardDialog.getByRole("button", { name: "确认放弃", exact: true });
  assert.equal(await continueEditing.evaluate((element) => document.activeElement === element), true, "discard confirmation must focus the safe action first");
  await continueEditing.press("Shift+Tab");
  assert.equal(await confirmDiscard.evaluate((element) => document.activeElement === element), true, "discard confirmation must trap backward Tab");
  await confirmDiscard.press("Tab");
  assert.equal(await continueEditing.evaluate((element) => document.activeElement === element), true, "discard confirmation must trap forward Tab");
  await page.keyboard.press("Escape");
  await discardDialog.waitFor({ state: "detached" });
  assert.equal(await scopedDrawerClose.evaluate((element) => document.activeElement === element), true, "Escape must restore focus to the drawer close button");
  await scopedDrawerClose.click();
  discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await drawer.waitFor({ state: "detached" });

  await page.getByRole("button", { name: `退出订单 ${SMOKE_ORDER.orderNo} 上下文`, exact: true }).click();
  await page.getByText("共 301 条", { exact: true }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("expense-order-no"), null);
  assert.equal(new URL(page.url()).searchParams.get("expense-crm-customer"), null);
  const unscopedGets = requestLog.filter((entry) => (
    entry.resource === "expense-records" && entry.method === "GET"
    && !("contractId" in entry.search) && !("orderNo" in entry.search) && !("customerId" in entry.search)
  ));
  assert.deepEqual([...new Set(unscopedGets.map((entry) => Number(entry.search.page)))].sort((a, b) => a - b), [1, 2, 3, 4], "301 expense records must load all four backend pages");
  const contractPreloads = requestLog.filter((entry) => entry.resource === "contracts" && !entry.search.q);
  const customerPreloads = requestLog.filter((entry) => entry.resource === "customers" && !entry.search.q);
  assert.ok(contractPreloads.length >= 1 && contractPreloads.every((entry) => entry.search.page === "1" && entry.search.pageSize === "50"), "contract choices must preload only a bounded first page");
  assert.ok(customerPreloads.length >= 1 && customerPreloads.every((entry) => entry.search.reference === "1" && entry.search.limit === "50" && !("page" in entry.search) && !("pageSize" in entry.search)), "customer choices must use the bounded CRM reference endpoint instead of loading full customer records");
  assert.equal(requestLog.some((entry) => ["contracts", "customers"].includes(entry.resource) && Number(entry.search.page) > 1), false, "opening the expense drawer must never crawl later customer or contract pages");

  const expectedHeaders = ["序号", "费用名称", "费用类型", "费用日期", "我司主体", "总金额", "已分摊", "待分摊", "状态", "登记人", "更新时间"];
  assert.deepEqual(await table.locator(".expense-list-column-headings th").allTextContents(), expectedHeaders);
  const expectedHeaderWidths = [48, 220, 110, 120, 190, 135, 135, 135, 100, 120, 170];
  const minimumTableWidth = expectedHeaderWidths.reduce((sum, width) => sum + width, 0);
  const tableMetrics = await table.evaluate((node) => {
    const scroll = node.closest(".crm-expense-list-scroll");
    return {
      headerWidths: [...node.querySelectorAll(".expense-list-column-headings th")].map((cell) => cell.getBoundingClientRect().width),
      scrollClientWidth: scroll?.clientWidth || 0,
      scrollWidth: scroll?.scrollWidth || 0,
      scrollTabIndex: scroll?.tabIndex,
      scrollbarWidth: scroll ? getComputedStyle(scroll).scrollbarWidth : "",
      scrollbarGutter: scroll ? getComputedStyle(scroll).scrollbarGutter : "",
    };
  });
  if (tableMetrics.scrollClientWidth < minimumTableWidth) {
    expectedHeaderWidths.forEach((expected, index) => {
      assert.ok(Math.abs(tableMetrics.headerWidths[index] - expected) <= 1, `${expectedHeaders[index]} column width must match CRM`);
    });
    assert.ok(tableMetrics.scrollWidth > tableMetrics.scrollClientWidth, "the CRM table must retain horizontal scrolling in a narrow workspace");
  } else {
    expectedHeaderWidths.forEach((minimum, index) => {
      assert.ok(tableMetrics.headerWidths[index] + 1 >= minimum, `${expectedHeaders[index]} column must retain its CRM minimum width`);
    });
    assert.ok(tableMetrics.scrollWidth <= tableMetrics.scrollClientWidth + 1, "the expense table must use available width without unnecessary horizontal overflow");
  }
  assert.equal(tableMetrics.scrollTabIndex, 0, "the wide expense table must be keyboard focusable");
  assert.notEqual(tableMetrics.scrollbarWidth, "none", "the horizontal expense scrollbar must remain visible");
  assert.match(tableMetrics.scrollbarGutter, /stable/, "the expense table must reserve stable scrollbar space");

  const firstExpenseRow = table.locator("tbody tr").first();
  await page.locator(".crm-expense-list-scroll").evaluate((element) => { element.scrollLeft = 180; });
  await firstExpenseRow.hover();
  const frozenHoverAlphas = await firstExpenseRow.locator("td").evaluateAll((cells) => cells.slice(0, 2).map((cell) => {
    const color = getComputedStyle(cell).backgroundColor;
    const channels = color.match(/[\d.]+/g)?.map(Number) || [];
    return channels.length >= 4 ? channels[3] : 1;
  }));
  assert.ok(
    frozenHoverAlphas.every((alpha) => alpha === 1),
    `frozen expense cells must use opaque hover backgrounds: ${frozenHoverAlphas.join(", ")}`,
  );

  const requiredColumnFilters = ["费用名称筛选", "费用类型筛选", "费用日期筛选", "我司主体筛选", "状态筛选", "登记人筛选"];
  for (const label of requiredColumnFilters) {
    assert.equal(await page.getByRole("searchbox", { name: label, exact: true }).count(), 1, `${label} must be available in the expense table`);
  }
  const expenseNameFilter = page.getByRole("searchbox", { name: "费用名称筛选", exact: true });
  await expenseNameFilter.fill(tailExpense.name);
  await table.getByRole("row", { name: new RegExp(tailExpense.name) }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("expense-name"), tailExpense.name, "column filters must be reproducible in the URL");
  await page.getByRole("button", { name: "清除费用名称筛选", exact: true }).click();
  const totalAmountFilter = page.getByRole("searchbox", { name: "总金额筛选", exact: true });
  await totalAmountFilter.fill("50.00");
  await table.getByRole("row", { name: /分页费用/ }).first().waitFor();
  assert.ok(await table.getByRole("row", { name: /分页费用/ }).count() > 0, "formatted money filters must match numeric API values");
  await page.getByRole("button", { name: "重置筛选", exact: true }).click();
  assert.equal(await totalAmountFilter.inputValue(), "", "reset must clear all column filters in one action");
  assert.equal(new URL(page.url()).searchParams.get("expense-total"), null, "reset must clear filter URL state");

  expenseListFailuresRemaining = 1;
  expectedFailureConsoleBudget += 1;
  await page.getByRole("button", { name: "刷新", exact: true }).click();
  const listLoadError = table.getByRole("alert").filter({ hasText: "模拟费用列表暂时不可用" });
  await listLoadError.waitFor();
  assert.equal(await table.getByText(/暂无费用记录/).count(), 0, "a list error must not be reported as an empty result");
  await listLoadError.getByRole("button", { name: "重新加载", exact: true }).click();
  await table.getByRole("row", { name: /自动化运输费用/ }).waitFor();

  const staleRaceExpense = expenseRow(901, { name: "旧请求费用结果", status: "待分摊" });
  const latestRaceExpense = expenseRow(902, { name: "最新请求费用结果", status: "待分摊" });
  expenseListResponseOverrides.push(
    { items: [staleRaceExpense], delayMs: 250 },
    { items: [latestRaceExpense], delayMs: 0 },
  );
  const firstRaceRequest = page.waitForRequest((request) => (
    request.method() === "GET" && new URL(request.url()).pathname.endsWith("/crm-parity/expense-records")
  ));
  await page.getByRole("button", { name: "刷新", exact: true }).click();
  await firstRaceRequest;
  await page.evaluate(() => window.dispatchEvent(new PopStateEvent("popstate")));
  await table.getByRole("row", { name: /最新请求费用结果/ }).waitFor();
  await page.waitForTimeout(300);
  assert.equal(await table.getByRole("row", { name: /旧请求费用结果/ }).count(), 0, "a slower stale expense request must not overwrite the latest list");
  assert.equal(await table.getByRole("row", { name: /最新请求费用结果/ }).count(), 1, "the latest expense request must own the visible list state");
  await page.getByRole("button", { name: "刷新", exact: true }).click();
  await table.getByRole("row", { name: /自动化运输费用/ }).waitFor();

  await page.getByRole("button", { name: "下一页", exact: true }).click();
  assert.equal(new URL(page.url()).searchParams.get("expense-page"), "2", "local pagination must be reproducible in the URL");
  await page.getByRole("button", { name: "上一页", exact: true }).click();
  assert.equal(new URL(page.url()).searchParams.get("expense-page"), null);
  await statusTabs.getByRole("tab", { name: /^已归集\s+\d+$/ }).click();
  assert.equal(new URL(page.url()).searchParams.get("expense-stage"), "已归集", "status tab state must use the visible CRM status in the URL");
  await statusTabs.getByRole("tab", { name: /^全部\s+\d+$/ }).click();

  assert.ok(Math.abs((await expenseSearch.boundingBox()).width - 224) <= 1, "expense search width must match CRM");
  await expenseSearch.fill(tailExpense.name);
  await table.getByRole("row", { name: new RegExp(tailExpense.name) }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("expense-q"), tailExpense.name);
  await page.getByRole("button", { name: "清除费用搜索", exact: true }).click();

  const expenseListScroll = page.locator(".crm-expense-list-scroll");
  await expenseListScroll.evaluate((element) => { element.scrollLeft = 180; });
  const listScrollBefore = await expenseListScroll.evaluate((element) => element.scrollLeft);
  const documentScrollBefore = await page.evaluate(() => window.scrollY);
  await table.getByRole("row", { name: /自动化运输费用/ }).click();
  drawer = page.getByRole("dialog", { name: "自动化运输费用", exact: true });
  await drawer.waitFor();
  const drawerBox = await drawer.boundingBox();
  const expectedDrawerWidth = Math.min(960, viewportWidth * 0.96);
  assert.ok(drawerBox && Math.abs(drawerBox.width - expectedDrawerWidth) <= 1 && drawerBox.y === 0 && Math.abs(drawerBox.height - viewportHeight) <= 1, "expense drawer must fit the desktop viewport");
  const footerBox = await drawer.locator(".expense-drawer-footer").boundingBox();
  assert.ok(footerBox && footerBox.y + footerBox.height <= viewportHeight + 1, "drawer actions must remain visible");
  await drawer.getByText("历史费用凭证.pdf", { exact: true }).waitFor();
  assert.equal(await drawer.getByRole("button", { name: "下载历史费用凭证.pdf", exact: true }).count(), 1);

  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  await drawer.getByLabel("费用附件文件", { exact: true }).setInputFiles({
    name: "自动化费用凭证.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("expense attachment smoke"),
  });
  await drawer.getByText("待上传", { exact: true }).waitFor();
  let removePending = drawer.getByRole("button", { name: "移除自动化费用凭证.pdf", exact: true });
  await removePending.click();
  let attachmentDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDialog.waitFor();
  assert.match(await attachmentDialog.getByText(/待上传附件/).textContent(), /待上传附件/, "pending attachments must explain their removal scope");
  await page.keyboard.press("Escape");
  await attachmentDialog.waitFor({ state: "detached" });
  assert.equal(await removePending.evaluate((element) => document.activeElement === element), true, "cancelling pending attachment removal must restore focus");
  assert.equal(await drawer.getByText("自动化费用凭证.pdf", { exact: true }).count(), 1, "cancelling must keep the pending attachment");
  await removePending.click();
  attachmentDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDialog.getByRole("button", { name: "确认删除", exact: true }).click();
  await attachmentDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.getByText("自动化费用凭证.pdf", { exact: true }).count(), 0, "confirming must remove the pending attachment locally");
  assert.equal(attachmentUploads.length, 0, "removing a pending attachment must not call the upload API");
  await drawer.getByLabel("费用附件文件", { exact: true }).setInputFiles({
    name: "自动化费用凭证.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("expense attachment smoke"),
  });
  const removeExisting = drawer.getByRole("button", { name: "移除历史费用凭证.pdf", exact: true });
  await removeExisting.click();
  attachmentDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDialog.waitFor();
  await attachmentDialog.getByText("历史费用凭证.pdf", { exact: true }).waitFor();
  const attachmentCancel = attachmentDialog.getByRole("button", { name: "取消", exact: true });
  assert.equal(await attachmentCancel.evaluate((element) => document.activeElement === element), true, "attachment confirmation must receive focus");
  await attachmentCancel.click();
  await attachmentDialog.waitFor({ state: "detached" });
  assert.equal(await removeExisting.evaluate((element) => document.activeElement === element), true, "cancel must restore focus to the attachment remove button");
  assert.equal(await drawer.getByText("历史费用凭证.pdf", { exact: true }).count(), 1, "cancel must keep the attachment");
  assert.equal(attachmentDeletes.length, 0, "opening or cancelling confirmation must not call DELETE");
  await removeExisting.click();
  attachmentDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await attachmentDialog.getByRole("button", { name: "确认删除", exact: true }).click();
  await attachmentDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.getByText("历史费用凭证.pdf", { exact: true }).count(), 0, "confirmation must mark the attachment for removal");
  assert.equal(attachmentDeletes.length, 0, "attachment DELETE must wait until the expense is saved");

  await drawer.getByRole("textbox", { name: "费用名称", exact: true }).fill("自动化运输费用（已编辑）");
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  drawer = page.getByRole("dialog", { name: "自动化运输费用（已编辑）", exact: true });
  await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();
  assert.equal(updatedPayload?.name, "自动化运输费用（已编辑）");
  assert.deepEqual(attachmentDeletes, [{ expenseId: contextExpense.id, attachmentId: "ATT-EXISTING-001" }]);
  assert.deepEqual(attachmentUploads, [contextExpense.id]);
  assert.equal(await drawer.getByText("自动化费用凭证.pdf", { exact: true }).count(), 1);
  if (drawerScreenshotPath) await page.screenshot({ path: drawerScreenshotPath });
  await drawer.getByRole("button", { name: "关闭费用详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(await expenseListScroll.evaluate((element) => element.scrollLeft), listScrollBefore, "closing the drawer must preserve table scroll");
  assert.equal(await page.evaluate(() => window.scrollY), documentScrollBefore, "drawer actions must not pull the page to the top");

  await table.getByRole("row", { name: /自动化运输费用（已编辑）/ }).click();
  drawer = page.getByRole("dialog", { name: "自动化运输费用（已编辑）", exact: true });
  await drawer.getByRole("button", { name: "删除", exact: true }).click();
  let recordDeleteDialog = page.getByRole("alertdialog", { name: "确认删除这条费用记录？", exact: true });
  await recordDeleteDialog.waitFor();
  await recordDeleteDialog.getByRole("button", { name: "取消", exact: true }).click();
  await recordDeleteDialog.waitFor({ state: "detached" });
  await drawer.getByRole("button", { name: "删除", exact: true }).click();
  recordDeleteDialog = page.getByRole("alertdialog", { name: "确认删除这条费用记录？", exact: true });
  await recordDeleteDialog.getByRole("button", { name: "确认删除", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(deletedExpenseId, contextExpense.id);
  assert.equal(await table.getByRole("row", { name: /自动化运输费用（已编辑）/ }).count(), 0);

  await page.getByRole("button", { name: "新增费用", exact: true }).click();
  drawer = page.getByRole("dialog", { name: "新增费用", exact: true });
  await drawer.getByText("暂无分摊明细", { exact: true }).waitFor();
  await drawer.getByRole("spinbutton", { name: "费用总金额（元）", exact: true }).fill("22");
  await drawer.getByRole("button", { name: "添加分摊", exact: true }).click();
  await drawer.getByRole("button", { name: "关闭费用详情", exact: true }).click();
  discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await drawer.waitFor({ state: "detached" });

  await page.getByRole("button", { name: "新增费用", exact: true }).click();
  drawer = page.getByRole("dialog", { name: "新增费用", exact: true });
  await drawer.getByText("暂无分摊明细", { exact: true }).waitFor();
  assert.equal(await drawer.getByRole("spinbutton", { name: "费用总金额（元）", exact: true }).inputValue(), "", "discarding a draft must clear its amount before the next create");
  assert.equal(await drawer.getByLabel("第1条分摊精度", { exact: true }).count(), 0, "discarding a draft must clear its allocations before the next create");
  assert.equal(await drawer.getByText("¥0.00", { exact: true }).count(), 3, "a reopened create drawer must reset all allocation totals");
  if (createScreenshotPath) await page.screenshot({ path: createScreenshotPath });
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  let saveError = drawer.locator('[data-ai-state="expense.save-error"]');
  await saveError.getByText("请填写费用名称", { exact: true }).waitFor();
  const expenseName = drawer.getByRole("textbox", { name: "费用名称", exact: true });
  assert.equal(await expenseName.evaluate((element) => document.activeElement === element), true, "validation must focus the first invalid expense field");

  await drawer.getByRole("button", { name: "添加分摊", exact: true }).click();
  const allocationLevel = drawer.getByLabel("第1条分摊精度", { exact: true });
  await allocationLevel.click();
  for (const label of ["业务员", "客户", "合同"]) {
    assert.equal(await page.getByRole("option", { name: label, exact: true }).count(), 1, `${label} allocation level`);
  }
  await page.getByRole("option", { name: "合同", exact: true }).click();
  const allocationTarget = drawer.getByLabel("第1条分摊目标", { exact: true });
  await allocationTarget.click();
  await allocationTarget.fill(TAIL_CONTRACT.contractNo);
  await page.getByRole("option", { name: new RegExp(TAIL_CONTRACT.contractNo) }).click();
  assert.match(await allocationTarget.inputValue(), new RegExp(TAIL_CONTRACT.contractNo), "a contract from the final API page must remain selectable");
  await allocationTarget.click();
  await page.keyboard.press("Escape");
  assert.match(await allocationTarget.inputValue(), new RegExp(TAIL_CONTRACT.contractNo), "a remotely selected contract must keep its visible label after reopening");
  assert.ok(requestLog.some((entry) => entry.resource === "contracts" && entry.search.q === TAIL_CONTRACT.contractNo && entry.search.page === "1"), "contract target search must use a bounded remote keyword request");
  await allocationLevel.click();
  await page.getByRole("option", { name: "客户", exact: true }).click();
  await allocationTarget.click();
  await allocationTarget.fill("分页尾部客户");
  await page.getByRole("option", { name: "分页尾部客户", exact: true }).click();
  assert.equal(await allocationTarget.inputValue(), "分页尾部客户");
  await allocationTarget.click();
  await page.keyboard.press("Escape");
  assert.equal(await allocationTarget.inputValue(), "分页尾部客户", "a remotely selected customer must keep its visible label after reopening");
  assert.ok(requestLog.some((entry) => entry.resource === "customers" && entry.search.q === "分页尾部客户" && entry.search.reference === "1" && entry.search.limit === "50"), "customer target search must use the bounded CRM reference keyword request");
  await allocationLevel.click();
  await page.getByRole("option", { name: "业务员", exact: true }).click();
  await allocationTarget.click();
  await allocationTarget.fill("分页尾部人员");
  await page.getByRole("option", { name: "分页尾部人员", exact: true }).click();
  assert.equal(await allocationTarget.inputValue(), "分页尾部人员");

  await expenseName.fill("无合同待分摊费用");
  const companySelect = drawer.getByLabel("我司主体", { exact: true });
  await companySelect.click();
  await page.getByRole("option", { name: COMPANY.companyName, exact: true }).click();
  const totalAmount = drawer.getByRole("spinbutton", { name: "费用总金额（元）", exact: true });
  await totalAmount.fill("88.60");
  await drawer.getByRole("spinbutton", { name: "第1条分摊金额", exact: true }).fill("10");
  await drawer.getByRole("button", { name: "添加分摊", exact: true }).click();
  const duplicateTarget = drawer.getByLabel("第2条分摊目标", { exact: true });
  await duplicateTarget.click();
  await duplicateTarget.fill("分页尾部人员");
  await page.getByRole("option", { name: "分页尾部人员", exact: true }).click();
  await drawer.getByRole("spinbutton", { name: "第2条分摊金额", exact: true }).fill("10");
  const expensePostsBeforeValidation = requestLog.filter((entry) => entry.resource === "expense-records" && entry.method === "POST").length;
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  await saveError.getByText("同一分摊目标不能重复", { exact: true }).waitFor();
  assert.equal(requestLog.filter((entry) => entry.resource === "expense-records" && entry.method === "POST").length, expensePostsBeforeValidation, "duplicate allocations must be rejected before the API request");
  assert.equal(await duplicateTarget.evaluate((element) => document.activeElement === element), true, "duplicate allocation validation must focus the repeated target");

  await drawer.getByRole("button", { name: "删除第2条分摊", exact: true }).click();
  await drawer.getByRole("spinbutton", { name: "第1条分摊金额", exact: true }).fill("100");
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  await saveError.getByText("分摊金额合计超过费用总金额¥11.40", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "删除第1条分摊", exact: true }).click();

  await drawer.getByLabel("费用附件文件", { exact: true }).setInputFiles({
    name: "待重试费用凭证.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("expense attachment retry smoke"),
  });
  const drawerBody = drawer.locator('[data-ai-component="expense.drawer.body"]');
  await drawerBody.evaluate((element) => { element.scrollTop = element.scrollHeight; });
  const attachmentSection = drawer.getByRole("heading", { name: "费用附件", exact: true }).locator("xpath=ancestor::section[1]");
  const bodyAttachmentAndFooter = await Promise.all([
    drawerBody.boundingBox(),
    attachmentSection.boundingBox(),
    drawer.locator(".expense-drawer-footer").boundingBox(),
  ]);
  assert.ok(
    bodyAttachmentAndFooter.every(Boolean)
      && bodyAttachmentAndFooter[0].y + bodyAttachmentAndFooter[0].height <= bodyAttachmentAndFooter[2].y + 1,
    "the fixed action footer must not cover the scrollable expense form",
  );
  const attachmentFooterClearance = bodyAttachmentAndFooter[2].y
    - (bodyAttachmentAndFooter[1].y + bodyAttachmentAndFooter[1].height);
  assert.ok(attachmentFooterClearance >= 16, `the attachment section must retain clearance above the footer after scrolling to the bottom: ${attachmentFooterClearance}px`);
  if (createBottomScreenshotPath) await page.screenshot({ path: createBottomScreenshotPath });

  attachmentUploadFailuresRemaining = 1;
  expectedFailureConsoleBudget += 1;
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  drawer = page.getByRole("dialog", { name: "无合同待分摊费用", exact: true });
  saveError = drawer.locator('[data-ai-state="expense.save-error"]');
  await saveError.getByText(/费用记录已保存，但附件处理失败：.*模拟附件服务暂时不可用/).waitFor();
  assert.equal(requestLog.filter((entry) => entry.resource === "expense-records" && entry.method === "POST").length, expensePostsBeforeValidation + 1, "a failed attachment must leave exactly one newly created expense record");
  await drawer.getByText("待上传", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();
  assert.equal(createdPayload?.name, "无合同待分摊费用");
  assert.deepEqual(createdPayload?.allocations, []);
  assert.equal(requestLog.filter((entry) => entry.resource === "expense-records" && entry.method === "POST").length, expensePostsBeforeValidation + 1, "retrying attachments must update the saved record instead of creating a duplicate");
  assert.equal(requestLog.filter((entry) => entry.resource === "expense-records/PAGED-EXPENSE-302" && entry.method === "PUT").length, 0, "an attachment-only retry must not PUT an unchanged core record with a stale revision");
  await drawer.getByText("待重试费用凭证.pdf", { exact: true }).waitFor();
  await drawer.getByRole("button", { name: "关闭费用详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await table.getByRole("row", { name: /无合同待分摊费用/ }).waitFor();

  await expenseSearch.fill("不存在的费用空态验收");
  await table.getByText("当前筛选条件下暂无费用记录", { exact: true }).waitFor();
  assert.equal(new URL(page.url()).searchParams.get("expense-q"), "不存在的费用空态验收");
  await page.getByRole("button", { name: "清除费用搜索", exact: true }).click();
  await table.getByRole("row", { name: /无合同待分摊费用/ }).waitFor();
  if (screenshotPath) await page.screenshot({ path: screenshotPath });

  expenseRows.unshift(structuredClone(drawerOnlyListExpense));
  const orderUrl = new URL(baseUrl);
  orderUrl.search = "";
  orderUrl.hash = "/orders";
  await page.goto(orderUrl.href, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const orderPage = page.locator('[data-crm-parity-page="orders"]');
  const orderRow = orderPage.getByRole("row", {
    name: `打开订单 ${CONTEXT_CONTRACT.name} 详情`,
    exact: true,
  });
  await orderRow.waitFor();
  await orderRow.click();

  const orderDrawer = page.getByRole("dialog", { name: CONTEXT_CONTRACT.name, exact: true });
  await orderDrawer.waitFor();
  const orderStageTabs = orderDrawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  await orderStageTabs.getByRole("tab", { name: /费用$/ }).click();
  const expenseViewTabs = orderDrawer.getByRole("tablist", { name: "费用视图", exact: true });
  await expenseViewTabs.waitFor();
  await expenseViewTabs.getByRole("tab", { name: "已登记", exact: true }).click();
  const orderExpenseTable = orderDrawer.getByRole("table", { name: "当前订单已登记费用", exact: true });
  const snapshotExpenseRow = orderExpenseTable.getByRole("row", {
    name: `查看已登记费用：${drawerOnlyListExpense.name}`,
    exact: true,
  });
  await snapshotExpenseRow.waitFor();
  assert.equal(await orderExpenseTable.getByText(drawerOnlyDetailExpense.name, { exact: true }).count(), 0, "the order ledger must begin with the intentionally stale list snapshot");

  const detailGetsBefore = requestLog.filter((entry) => (
    entry.resource === `expense-records/${DRAWER_ONLY_EXPENSE_ID}` && entry.method === "GET"
  )).length;
  const detailRequest = page.waitForRequest((request) => (
    request.method() === "GET"
    && new URL(request.url()).pathname.endsWith(`/crm-parity/expense-records/${DRAWER_ONLY_EXPENSE_ID}`)
  ));
  await snapshotExpenseRow.click();
  await detailRequest;
  drawer = page.getByRole("dialog", { name: drawerOnlyDetailExpense.name, exact: true });
  await drawer.waitFor();
  assert.equal(
    requestLog.filter((entry) => entry.resource === `expense-records/${DRAWER_ONLY_EXPENSE_ID}` && entry.method === "GET").length,
    detailGetsBefore + 1,
    "opening an expense from the order-detail drawer must request its latest single-record detail",
  );
  assert.equal(await page.getByRole("dialog", { name: drawerOnlyListExpense.name, exact: true }).count(), 0, "the stale list snapshot must not title the expense drawer");
  assert.equal(await drawer.getByLabel("费用名称", { exact: true }).inputValue(), drawerOnlyDetailExpense.name, "drawerOnly must render the latest expense name");
  assert.equal(await drawer.getByLabel("费用类型", { exact: true }).inputValue(), drawerOnlyDetailExpense.expenseType, "drawerOnly must render the latest expense type");
  assert.equal(await drawer.getByLabel("费用日期", { exact: true }).inputValue(), drawerOnlyDetailExpense.expenseDate, "drawerOnly must render the latest expense date");
  assert.equal(await drawer.getByRole("spinbutton", { name: "费用总金额（元）", exact: true }).inputValue(), String(drawerOnlyDetailExpense.totalAmount), "drawerOnly must render the latest expense amount");
  assert.equal(await drawer.getByRole("textbox", { name: "说明", exact: true }).inputValue(), drawerOnlyDetailExpense.note, "drawerOnly must render the latest expense note");

  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  await drawer.getByLabel("费用名称", { exact: true }).fill(`${drawerOnlyDetailExpense.name}（已验证）`);
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(drawerOnlyUpdatedPayload?.updatedAt, DRAWER_ONLY_DETAIL_REVISION, "drawerOnly edits must submit the latest detail revision instead of the stale list revision");

  assert.deepEqual(problems, []);
  assert.equal(expectedFailureConsoleBudget, 0, "all simulated service failures must be observed by the browser");
  console.log(JSON.stringify({
    ok: true,
    exactOrderScope: true,
    statusTabsInline: true,
    backendPages: 4,
    boundedRemoteOptions: true,
    editAndDelete: true,
    allocationValidation: true,
    attachmentRetryIdempotent: true,
    attachmentConfirmation: true,
    pendingAttachmentConfirmation: true,
    columnFilters: true,
    statusTabKeyboard: true,
    listErrorRetry: true,
    latestListRequestWins: true,
    discardDialogFocus: true,
    discardedDraftReset: true,
    stableIsoDate: true,
    allocationControlAlignment: true,
    attachmentFooterClearance: true,
    drawerOnlyFreshDetail: true,
    drawerOnlyFreshRevision: true,
    emptyState: true,
    viewport: `${viewportWidth}x${viewportHeight}`,
  }));
} finally {
  await browser.close();
}
