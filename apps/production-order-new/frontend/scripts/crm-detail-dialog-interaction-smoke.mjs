import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

const contract = {
  id: "CRM-DIALOG-CONTRACT-001",
  opportunityId: "CRM-DIALOG-OPPORTUNITY-001",
  contractNo: "CRM-DIALOG-001",
  name: "CRM 合同弹层专项",
  customerName: "CRM 弹层专项客户",
  status: "待审核",
  contractStage: "商务审核",
  contractType: "标准合同",
  contractAmount: 100,
  projectTotalAmount: 120,
  productCount: 1,
  canContractReview: true,
  contractDetails: {
    productLines: [{
      id: "CRM-DIALOG-LINE-001",
      productName: "专项产品",
      quantity: 1,
      salePrice: 100,
      taxRate: 13,
    }],
  },
};
const customer = {
  id: "CRM-DIALOG-CUSTOMER-001",
  name: "CRM 弹层专项客户有限公司",
  shortName: "CRM 弹层专项客户",
  level: "A类客户",
  owner: "专项业务员",
  department: "销售部",
};
const opportunity = {
  id: "CRM-DIALOG-OPPORTUNITY-002",
  opportunityId: "CRM-DIALOG-OPPORTUNITY-002",
  name: "CRM 客户抽屉项目订单专项",
  stage: "项目签订",
  owner: "专项业务员",
  ourAmount: 100,
  totalAmount: 120,
  expectedCloseDate: "2099-01-01",
};

let reviewRequests = 0;
const crmTrace = [];
let releaseReview;
let markReviewStarted;
const reviewGate = new Promise((resolve) => { releaseReview = resolve; });
const reviewStarted = new Promise((resolve) => { markReviewStarted = resolve; });

function json(route, body, status = 200) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

function documentLock(page) {
  return page.evaluate(() => ({
    htmlOverflow: document.documentElement.style.overflow,
    bodyOverflow: document.body.style.overflow,
    htmlOverscroll: document.documentElement.style.overscrollBehavior,
    bodyOverscroll: document.body.style.overscrollBehavior,
  }));
}

async function assertFocusInside(page, locator, message) {
  assert.equal(await locator.evaluate((root) => root.contains(document.activeElement)), true, message);
}

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  await page.route(/\/api\/production-order-new\/crm-contracts(?:\/[^?]*)?(?:\?.*)?$/, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    crmTrace.push(`${request.method()} ${path}`);
    if (request.method() === "GET" && path === "/api/production-order-new/crm-contracts") {
      return json(route, { ok: true, items: [structuredClone(contract)], total: 1, page: 1, pageSize: 20, totalPages: 1 });
    }
    if (request.method() === "GET" && path.startsWith("/api/production-order-new/crm-contracts/")) {
      return json(route, { ok: true, item: structuredClone(contract) });
    }
    if (request.method() === "POST" && path === `/api/production-order-new/crm-contracts/${contract.id}/review`) {
      reviewRequests += 1;
      markReviewStarted();
      await reviewGate;
      return json(route, { ok: false, error: "合同审核接口故障" }, 500);
    }
    return route.fallback();
  });

  await page.route(/\/api\/production-order-new\/crm-customers(?:\/[^?]*)?(?:\?.*)?$/, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    if (request.method() === "GET" && path === "/api/production-order-new/crm-customers") {
      return json(route, {
        ok: true,
        items: [structuredClone(customer)],
        total: 1,
        page: 1,
        pageSize: 20,
        filterOptions: {},
      });
    }
    if (request.method() === "GET" && path.startsWith("/api/production-order-new/crm-customers/")) {
      return json(route, {
        ok: true,
        item: structuredClone(customer),
        contacts: [],
        visits: [],
        opportunities: [structuredClone(opportunity)],
        wonOpportunities: [structuredClone(opportunity)],
      });
    }
    return route.fallback();
  });

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  await page.goto(baseUrl, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.evaluate(async () => {
    document.querySelector("#app")?.remove();
    const host = document.createElement("div");
    host.id = "crm-dialog-interaction-fixture";
    host.style.height = "100vh";
    document.body.append(host);
    const [{ createApp }, { default: Board }] = await Promise.all([
      import("/production-order-new/node_modules/.vite/deps/vue.js"),
      import("/production-order-new/src/components/shipping/CrmCustomerContractBoard.vue"),
    ]);
    window.__crmDialogInteractionFixture = createApp(Board, {
      view: "contracts",
      showTabs: true,
      crmPage: false,
    });
    window.__crmDialogInteractionFixture.mount(host);
  });

  const originalLock = await documentLock(page);
  const contractRow = page.locator(`tr[aria-label="打开合同 ${contract.contractNo} 详情"]`);
  await contractRow.waitFor();
  await contractRow.focus();
  await contractRow.press("Enter");

  let detail = page.getByRole("dialog", { name: "CRM合同详情", exact: true });
  await detail.waitFor();
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "关闭合同详情");
  let locked = await documentLock(page);
  assert.equal(locked.htmlOverflow, "hidden", "contract detail must lock document scrolling");
  assert.equal(locked.bodyOverflow, "hidden", "contract detail must lock body scrolling");

  await page.keyboard.press("Shift+Tab");
  await assertFocusInside(page, detail, "Shift+Tab must remain in contract detail");
  await page.keyboard.press("Tab");
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "关闭合同详情");

  const contractTabs = detail.getByRole("tablist", { name: "合同详情页签" });
  const contractBasicTab = contractTabs.getByRole("tab", { name: "基础信息", exact: true });
  const contractSigningTab = contractTabs.getByRole("tab", { name: "合同签订", exact: true });
  await contractBasicTab.focus();
  await contractBasicTab.press("ArrowRight");
  assert.equal(await contractSigningTab.getAttribute("aria-selected"), "true", "contract ArrowRight must activate the next tab");
  assert.equal(await contractSigningTab.getAttribute("tabindex"), "0", "active contract tab must be the only tab stop");
  assert.equal(await contractBasicTab.getAttribute("tabindex"), "-1", "inactive contract tab must leave the tab order");
  assert.equal(await detail.getByRole("tabpanel", { name: "合同签订" }).isVisible(), true, "contract tab must reveal its associated panel");
  await contractSigningTab.press("Home");
  assert.equal(await contractBasicTab.getAttribute("aria-selected"), "true", "contract Home must activate the first tab");
  await contractBasicTab.press("ArrowLeft");
  assert.equal(await contractSigningTab.getAttribute("aria-selected"), "true", "contract ArrowLeft must wrap to the final tab");
  await contractSigningTab.press("End");
  await contractSigningTab.press("ArrowRight");
  assert.equal(await contractBasicTab.getAttribute("aria-selected"), "true", "contract ArrowRight must wrap to the first tab");
  assert.equal(await contractBasicTab.evaluate((element) => document.activeElement === element), true, "contract tab activation must move focus with selection");

  const previewOpener = detail.locator('[data-ai-action="crm-contract.preview"]');
  await previewOpener.click();
  const preview = page.getByRole("dialog", { name: "CRM合同预览", exact: true });
  await preview.waitFor();
  await assertFocusInside(page, preview, "focus must enter the contract preview");
  await page.keyboard.press("Escape");
  await preview.waitFor({ state: "detached" });
  assert.equal(await detail.count(), 1, "closing preview with Escape must keep contract detail open");
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-action") === "crm-contract.preview");
  locked = await documentLock(page);
  assert.equal(locked.bodyOverflow, "hidden", "closing nested preview must keep parent scroll lock");

  const reviewOpener = detail.locator('[data-ai-action="crm-contract.review.open"]');
  assert.equal(
    await reviewOpener.count(),
    1,
    `review action must remain available for a reviewable contract (${crmTrace.join(", ")}; ${await detail.locator("h3").first().innerText()})`,
  );
  await reviewOpener.click();
  const review = page.getByRole("dialog", { name: "合同审核", exact: true });
  await review.waitFor();
  const contractAmount = review.locator('[data-ai-field="crm-contract.review.amount"]');
  const projectTotal = review.locator('[data-ai-field="crm-contract.review.project-total"]');
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-field") === "crm-contract.review.amount");

  const reviewClose = review.getByRole("button", { name: "关闭合同审核", exact: true });
  await reviewClose.focus();
  await page.keyboard.press("Shift+Tab");
  assert.equal(await page.locator('[data-ai-action="crm-contract.review.submit"]:focus').count(), 1, "review Tab trap must wrap to the last action");
  await page.keyboard.press("Tab");
  assert.equal(await reviewClose.evaluate((element) => element === document.activeElement), true, "review Tab trap must wrap back to close");

  await contractAmount.fill("101");
  await contractAmount.press("Escape");
  let discard = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discard.waitFor();
  await page.keyboard.press("Escape");
  await discard.waitFor({ state: "detached" });
  assert.equal(await review.count(), 1, "top-level Escape must close only the discard confirmation");
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-field") === "crm-contract.review.amount");
  locked = await documentLock(page);
  assert.equal(locked.bodyOverflow, "hidden", "closing discard confirmation must keep nested dialog locks");

  await contractAmount.fill("100");
  await projectTotal.fill("");
  const submit = review.locator('[data-ai-action="crm-contract.review.submit"]');
  await submit.click();
  await review.getByRole("alert").filter({ hasText: "合同金额、项目总金额不能为空" }).waitFor();
  assert.equal(reviewRequests, 0, "empty review amounts must be rejected before the API call");
  assert.equal(await projectTotal.evaluate((element) => element === document.activeElement), true, "validation must focus the empty amount field");

  await projectTotal.fill("120");
  await submit.evaluate((button) => {
    button.click();
    button.click();
  });
  await reviewStarted;
  assert.equal(reviewRequests, 1, "rapid review confirmation must issue one request");
  await page.waitForFunction(() => document.querySelector('[data-ai-action="crm-contract.review.submit"]')?.disabled);

  const busyBackdrop = page.getByRole("button", { name: "合同审核中，请稍候", exact: true }).first();
  const busyClose = page.getByRole("button", { name: "合同审核中，请稍候", exact: true }).last();
  const cancel = review.getByRole("button", { name: "取消", exact: true });
  assert.equal(await busyBackdrop.isDisabled(), true, "busy review backdrop must be disabled");
  assert.equal(await busyClose.isDisabled(), true, "busy review close must be disabled");
  assert.equal(await cancel.isDisabled(), true, "busy review cancel must be disabled");
  await page.keyboard.press("Escape");
  await busyBackdrop.dispatchEvent("click");
  await busyClose.dispatchEvent("click");
  await cancel.dispatchEvent("click");
  assert.equal(await review.count(), 1, "busy review must ignore every close path");

  releaseReview();
  await review.getByRole("alert").filter({ hasText: "合同审核接口故障" }).waitFor();
  assert.equal(await review.count(), 1, "review API failure must remain in the current dialog");
  await cancel.click();
  await review.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-action") === "crm-contract.review.open");
  assert.equal(await detail.count(), 1, "closing review must keep contract detail open");

  await page.keyboard.press("Escape");
  await detail.waitFor({ state: "detached" });
  await page.waitForFunction((label) => document.activeElement?.getAttribute("aria-label") === label, `打开合同 ${contract.contractNo} 详情`);
  assert.deepEqual(await documentLock(page), originalLock, "closing contract detail must restore document scroll styles");

  await page.getByRole("tab", { name: /^客户管理/ }).click();
  const customerRow = page.locator(`tr[aria-label="打开客户 ${customer.shortName} 详情"]`);
  await customerRow.waitFor();
  await customerRow.focus();
  await customerRow.press("Enter");
  detail = page.getByRole("dialog", { name: "CRM客户详情", exact: true });
  await detail.waitFor();
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "关闭客户详情");
  await page.keyboard.press("Shift+Tab");
  await assertFocusInside(page, detail, "Shift+Tab must remain in customer detail");
  await page.keyboard.press("Tab");
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "关闭客户详情");
  locked = await documentLock(page);
  assert.equal(locked.bodyOverflow, "hidden", "customer detail must lock document scrolling");

  const customerTabs = detail.getByRole("tablist", { name: "客户详情页签" });
  const customerBasicTab = customerTabs.getByRole("tab", { name: "基础信息", exact: true });
  const customerVisitsTab = customerTabs.getByRole("tab", { name: /^拜访记录/ });
  const customerOpportunityTab = customerTabs.getByRole("tab", { name: /^商机详情/ });
  const customerDealsTab = customerTabs.getByRole("tab", { name: /^历史成交/ });
  await customerBasicTab.focus();
  await customerBasicTab.press("ArrowRight");
  assert.equal(await customerVisitsTab.getAttribute("aria-selected"), "true", "customer ArrowRight must activate the next tab");
  assert.equal(await detail.getByRole("tabpanel", { name: /^拜访记录/ }).isVisible(), true, "customer tab must reveal its associated panel");
  await customerVisitsTab.press("End");
  assert.equal(await customerDealsTab.getAttribute("aria-selected"), "true", "customer End must activate the final tab");
  await customerDealsTab.press("Home");
  assert.equal(await customerBasicTab.getAttribute("aria-selected"), "true", "customer Home must activate the first tab");
  await customerBasicTab.press("ArrowLeft");
  assert.equal(await customerDealsTab.getAttribute("aria-selected"), "true", "customer ArrowLeft must wrap to the final tab");
  await customerDealsTab.press("ArrowRight");
  assert.equal(await customerBasicTab.getAttribute("aria-selected"), "true", "customer ArrowRight must wrap to the first tab");
  assert.equal(await customerBasicTab.getAttribute("tabindex"), "0", "active customer tab must be the only tab stop");
  assert.equal(await customerOpportunityTab.getAttribute("tabindex"), "-1", "inactive customer tabs must leave the tab order");
  await page.keyboard.press("Escape");
  await detail.waitFor({ state: "detached" });
  await page.waitForFunction((label) => document.activeElement?.getAttribute("aria-label") === label, `打开客户 ${customer.shortName} 详情`);
  assert.deepEqual(await documentLock(page), originalLock, "closing customer detail must restore document scroll styles");

  await customerRow.press("Enter");
  detail = page.getByRole("dialog", { name: "CRM客户详情", exact: true });
  await detail.waitFor();
  const reopenedCustomerTabs = detail.getByRole("tablist", { name: "客户详情页签" });
  await reopenedCustomerTabs.getByRole("tab", { name: /^商机详情/ }).click();
  const openOpportunityOrders = detail.getByRole("button", { name: `查看 ${opportunity.name} 的项目订单`, exact: true });
  await openOpportunityOrders.focus();
  await openOpportunityOrders.press("Enter");
  await detail.waitFor({ state: "detached" });
  await page.waitForFunction(
    (id) => new URLSearchParams(window.location.search).get("orders-crm") === id && window.location.hash === "#/orders",
    opportunity.opportunityId,
  );

  const unexpectedProblems = problems.filter((problem) => !problem.includes("server responded with a status of 500"));
  assert.deepEqual(unexpectedProblems, []);
  console.log(JSON.stringify({
    ok: true,
    drawers: ["contract", "customer"],
    nestedEscape: true,
    focusTrap: true,
    focusRestore: true,
    scrollLock: true,
    reviewRequests,
    busyCloseGuard: true,
    inlineReviewError: true,
    tabsKeyboard: true,
    customerRowActionKeyboard: true,
  }));
} finally {
  releaseReview?.();
  await browser.close();
}
