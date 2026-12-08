import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotPath = process.env.SPLIT_ORPHAN_SCREENSHOT_PATH || `/tmp/production-order-split-product-orphan-${process.pid}.png`;
const compactScreenshotPath = process.env.SPLIT_COMPACT_SCREENSHOT_PATH || `/tmp/production-order-split-compact-${process.pid}.png`;
const resultRightScreenshotPath = process.env.SPLIT_RESULT_RIGHT_SCREENSHOT_PATH || `/tmp/production-order-split-result-right-${process.pid}.png`;
const splitLockScreenshotPath = process.env.SPLIT_LOCK_SCREENSHOT_PATH || `/tmp/production-order-split-lock-${process.pid}.png`;
const splitDeleteScreenshotPath = process.env.SPLIT_DELETE_SCREENSHOT_PATH || `/tmp/production-order-split-delete-${process.pid}.png`;
const viewport = { width: 1440, height: 900 };
const expectedSplitOperationWidth = 112;
const splitOperationWidthTolerance = 1;

const customer = Object.freeze({
  id: "CRM-CUSTOMER-SPLIT-001",
  customerId: "CRM-CUSTOMER-SPLIT-001",
  name: "拆单回归客户",
  shortName: "拆单客户",
  fullName: "拆单回归客户有限公司",
  taxNumber: "91330100SPLIT0001",
  bankName: "拆单回归银行",
  bankAccount: "6222000000000001",
  businessAddress: "杭州市拆单回归路 1 号",
  businessPhone: "0571-88000001",
  owner: "拆单回归销售",
  ownerUserId: "split-sales-user",
  canEdit: true,
});

const company = Object.freeze({
  id: "CRM-COMPANY-SPLIT-001",
  companyName: "迈杰教育科技有限公司",
  fullName: "迈杰教育科技有限公司",
  taxNumber: "91330100SPLIT0002",
  bankName: "拆单回归银行杭州分行",
  bankAccount: "6222000000000002",
  address: "杭州市拆单回归路 2 号",
  phone: "0571-88000002",
});

const contractProductA = Object.freeze({
  id: "CONTRACT-LINE-A",
  productLineId: "CONTRACT-LINE-A",
  productId: "CONTRACT-PRODUCT-A",
  kingdeeCode: "KD-CONTRACT-A",
  productName: "合同产品 A",
  label: "合同产品 A",
  specModel: "CONTRACT-A-01",
  brandModel: "迈杰",
  unit: "套",
  quantity: 2,
  factoryPrice: 3000,
  salePrice: 5000,
  taxRate: 13,
  standardLeadDays: 15,
  remark: "拆单源产品",
});

const contractProductB = Object.freeze({
  id: "CONTRACT-LINE-B",
  productLineId: "CONTRACT-LINE-B",
  productId: "CONTRACT-PRODUCT-B",
  kingdeeCode: "KD-CONTRACT-B",
  productName: "合同产品 B",
  label: "合同产品 B",
  specModel: "CONTRACT-B-01",
  brandModel: "迈杰",
  unit: "套",
  quantity: 1,
  factoryPrice: 4000,
  salePrice: 6000,
  taxRate: 13,
  standardLeadDays: 20,
  remark: "保留的合同产品",
});

const splitCatalogProduct = Object.freeze({
  id: "CATALOG-SPLIT-PART-001",
  productId: "CATALOG-SPLIT-PART-001",
  productCode: "KD-SPLIT-PART-001",
  kingdeeCode: "KD-SPLIT-PART-001",
  label: "拆单保留组件",
  name: "拆单保留组件",
  productName: "拆单保留组件",
  abbr: "保留组件",
  model: "SPLIT-PART-01",
  specification: "SPLIT-PART-01",
  brand: "迈杰",
  quantityUnit: "件",
  unit: "件",
  productDomain: "自制设备",
  categoryA: "自制设备",
  categoryB: "拆单组件",
  lifecycle: "成熟产品",
  isEliminated: false,
});

const splitCatalogProductB = Object.freeze({
  id: "CATALOG-SPLIT-PART-002",
  productId: "CATALOG-SPLIT-PART-002",
  productCode: "9.1.18.0005+4.2.04.5027+4.2.07.0003+4.2.04.5144",
  kingdeeCode: "9.1.18.0005+4.2.04.5027+4.2.07.0003+4.2.04.5144",
  label: "拆单备用组件",
  name: "拆单备用组件",
  productName: "拆单备用组件",
  abbr: "备用组件",
  model: "SPLIT-PART-02",
  specification: "SPLIT-PART-02",
  brand: "迈杰",
  quantityUnit: "台",
  unit: "台",
  productDomain: "自制设备",
  categoryA: "自制设备",
  categoryB: "拆单组件",
  lifecycle: "成熟产品",
  isEliminated: false,
});

const opportunity = Object.freeze({
  id: "CRM-OPPORTUNITY-SPLIT-001",
  opportunityId: "CRM-OPPORTUNITY-SPLIT-001",
  name: "拆单孤儿回归项目",
  customerId: customer.id,
  customerName: customer.name,
  customerFullName: customer.fullName,
  customerBusinessInfo: customer,
  owner: "拆单回归销售",
  ownerUserId: "split-sales-user",
  businessUserName: "拆单回归商务",
  businessUserId: "split-business-user",
  stage: "签约",
});

let revision = 1;
let persistedContract = makeContract();
const writes = [];
const problems = [];
let splitWorkflowGate = null;
let splitSaveGate = null;
let splitSaveFailure = '';
let expectedSplitSaveFailureResponses = 0;
let expectedSplitSaveFailureConsoleErrors = 0;

assertIndependentLockTransitions();

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();

  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await installSplitRegressionMocks(page);

  page.on("console", (message) => {
    if (!["warning", "error"].includes(message.type())) return;
    const messageText = message.text();
    if (
      message.type() === "error"
      && expectedSplitSaveFailureConsoleErrors > 0
      && /Failed to load resource: the server responded with a status of 500/.test(messageText)
    ) {
      expectedSplitSaveFailureConsoleErrors -= 1;
      return;
    }
    problems.push(`console: ${messageText}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));
  page.on("response", (response) => {
    if (response.status() < 400) return;
    if (expectedSplitSaveFailureResponses > 0 && isSplitSaveResponse(response)) {
      expectedSplitSaveFailureResponses -= 1;
      return;
    }
    problems.push(`response: ${response.status()} ${response.url()}`);
  });

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await waitUntilReady(page);
  assert.deepEqual(page.viewportSize(), viewport, "the regression must run at the 1440x900 desktop baseline");

  let drawer = await openContractDrawer(page);
  const workflow = drawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  await workflow.waitFor();
  await drawer.getByText("未锁定", { exact: true }).waitFor();

  await selectWorkflowStage(drawer, "拆单");
  await assertSplitWorkspaceTabs(page, drawer);
  const detailFooter = drawer.locator("[data-sales-order-detail-footer]");
  await detailFooter.waitFor();
  assert.ok(
    await detailFooter.evaluate((element) => element.getBoundingClientRect().height >= 60),
    "the empty order-detail footer must preserve its action-bar height",
  );
  const initialSplitLockButton = detailFooter.getByRole("button", { name: "锁定拆单结果", exact: true });
  await initialSplitLockButton.waitFor();
  assert.equal(await initialSplitLockButton.count(), 1, "the split footer must expose one lock action");
  assert.equal(
    await initialSplitLockButton.isEnabled(),
    true,
    "contract fallback rows must be sufficient to lock a completed no-split result",
  );
  assert.equal(
    await drawer.getByRole("button", { name: /^(开始拆单|编辑拆单)$/ }).count(),
    0,
    "the split page must not require a separate start action",
  );

  assert.equal(
    await drawer.getByRole("tablist", { name: "拆单产品分类", exact: true }).count(),
    0,
    "the split result must not render a category rail",
  );

  const initialAllResultTable = await openSplitResultTable(drawer);
  assert.equal(await initialAllResultTable.count(), 1, "the split page must expose one combined result table");
  await assertContractFallbackRow(initialAllResultTable, contractProductA, "the initial combined result view");
  await assertContractFallbackRow(initialAllResultTable, contractProductB, "the initial combined result view");
  const initialResultScroller = initialAllResultTable.locator("xpath=..");
  const initialScrollLeft = await initialResultScroller.evaluate((element) => {
    element.scrollLeft = element.scrollWidth;
    return element.scrollLeft;
  });
  assert.ok(initialScrollLeft > 0, "the combined result table must be horizontally scrollable");
  await initialResultScroller.evaluate(element => { element.scrollLeft = 0; });

  const contractProductTable = await openContractProductTable(drawer);
  const sourceRow = contractProductTable.getByRole("row").filter({ hasText: contractProductA.productName });
  const sourceSplitButton = sourceRow.getByRole("button", { name: /^拆单/ });
  const untouchedSourceRow = contractProductTable.getByRole("row").filter({ hasText: contractProductB.productName });
  const untouchedSplitButton = untouchedSourceRow.getByRole("button", { name: /^拆单/ });
  assert.equal(await sourceSplitButton.count(), 1, "product A must expose one product-scoped split action");
  assert.equal(await sourceSplitButton.isEnabled(), true, "product A must allow splitting immediately");
  assert.equal((await sourceSplitButton.textContent()).trim(), "拆单", "an unsplit product must keep the plain split label");
  assert.equal((await untouchedSplitButton.textContent()).trim(), "拆单", "every unsplit product must keep the plain split label");
  assert.equal(await sourceSplitButton.evaluate(element => element.classList.contains("text-blue-700")), true, "an unsplit product must keep the blue split action");
  assert.equal(await untouchedSplitButton.evaluate(element => element.classList.contains("text-blue-700")), true, "an untouched product must keep the blue split action");
  await sourceSplitButton.click();

  const picker = page.getByRole("dialog", { name: "选择拆单产品", exact: true });
  await picker.waitFor();
  const catalogRow = picker.getByRole("row").filter({ hasText: splitCatalogProduct.label });
  const catalogRowB = picker.getByRole("row").filter({ hasText: splitCatalogProductB.label });
  await catalogRow.waitFor();
  await catalogRowB.waitFor();
  await catalogRow.click();
  await catalogRowB.click();
  const confirmSplit = picker.getByRole("button", { name: "确认拆单（2）", exact: true });
  assert.equal(await confirmSplit.isEnabled(), true, "choosing a catalog product must enable split confirmation");
  const [splitSaveResponse] = await Promise.all([
    page.waitForResponse(isSplitSaveResponse),
    confirmSplit.click(),
  ]);
  const splitResponseBody = await splitSaveResponse.json();
  await picker.waitFor({ state: "detached" });
  await sourceSplitButton.waitFor();
  assert.equal(await sourceSplitButton.isEnabled(), true, "the split action must recover after automatic saving");
  await page.waitForTimeout(120);
  assert.equal((await sourceSplitButton.textContent()).trim(), "拆单（2）", "the split action must visibly show the number of split product kinds");
  assert.equal(await sourceSplitButton.getAttribute("aria-label"), `拆单（2）：${contractProductA.productName}`, "the split action must expose its visible label and product");
  assert.equal(await sourceSplitButton.getAttribute("title"), `调整${contractProductA.productName}的2种拆单产品`, "the compact split action tooltip must retain the split count");
  assert.equal(
    await sourceSplitButton.evaluate(element => (
      element.classList.contains("border-amber-300")
      && element.classList.contains("bg-amber-50")
      && element.classList.contains("text-amber-700")
    )),
    true,
    "a split product must use the orange action state",
  );
  assert.equal((await untouchedSplitButton.textContent()).trim(), "拆单", "splitting product A must not change product B's count");
  assert.equal(await untouchedSplitButton.evaluate(element => element.classList.contains("text-blue-700")), true, "splitting product A must not change product B's blue action state");
  assert.equal(
    writes.filter((write) => write.payload.action === "save_split_products").length,
    1,
    "confirming the product picker must automatically save exactly once",
  );
  assert.equal(
    await detailFooter.getByRole("button", { name: "锁定拆单结果", exact: true }).isEnabled(),
    true,
    "automatic saving must expose the split lock action without another save confirmation",
  );
  assert.equal(
    await drawer.getByRole("button", { name: /^查看\(\d+\)$/ }).count(),
    0,
    "the source table must not duplicate the result-view action",
  );

  const allResultTable = await openSplitResultTable(drawer);
  const pendingResultRow = allResultTable.locator("tbody tr").filter({ hasText: splitCatalogProduct.label });
  const pendingResultRowB = allResultTable.locator("tbody tr").filter({ hasText: splitCatalogProductB.label });
  await pendingResultRow.waitFor();
  await pendingResultRowB.waitFor();
  assert.equal(
    await pendingResultRow.getByText(splitCatalogProduct.label, { exact: true }).count(),
    1,
    "the lower result table must show the saved split immediately",
  );
  assert.equal(
    await pendingResultRowB.getByText(splitCatalogProductB.label, { exact: true }).count(),
    1,
    "the lower result table must show every product from the confirmed split",
  );
  await assertContractFallbackRow(allResultTable, contractProductB, "the updated All result view");
  assert.equal(
    await allResultTable.locator("tbody tr").count(),
    3,
    "All must combine product A's two split rows with product B's unsplit fallback row",
  );
  assert.equal(
    await allResultTable.getByRole("spinbutton").count(),
    2,
    "only the two real split rows in All may expose actual-quantity editors",
  );
  const operationGeometry = await assertSplitResultLayout(
    page,
    drawer,
    contractProductTable,
    sourceRow,
    allResultTable,
    pendingResultRow,
    pendingResultRowB,
  );

  const savedQuantityInput = drawer.getByLabel(`${splitCatalogProduct.label}实际数量`, { exact: true });
  await savedQuantityInput.waitFor();
  assert.equal(await savedQuantityInput.isEnabled(), true, "saved split results must remain directly editable");
  assert.equal(
    await drawer.getByRole("button", { name: /^(开始拆单|编辑拆单)$/ }).count(),
    0,
    "saving must return to the direct-split idle state without a start action",
  );

  const splitWrites = writes.filter((write) => write.payload.action === "save_split_products");
  assert.equal(splitWrites.length, 1, "saving the split draft must issue exactly one save_split_products request");
  const [splitWrite] = splitWrites;
  assert.ok(splitWrite, "saving the split draft must issue save_split_products");
  assert.equal(splitWrite.contractLockedAtRequest, false, "an unlocked saved order must be allowed to start splitting");
  assert.equal(splitResponseBody.item.contractLocked, false, "saving a split must not implicitly lock the order");
  assert.equal(splitWrite.payload.splitProductLines.length, 2, "product A must produce both confirmed split results");
  assert.deepEqual(
    splitWrite.payload.splitProductLines.map((line) => line.sourceContractLineId),
    [contractProductA.id, contractProductA.id],
    "every saved split result must stay attached to product A",
  );
  assert.ok(
    splitWrite.payload.splitProductLines.every(line => line.sourceContractLineSnapshot?.productName === contractProductA.productName),
    "every split request row must carry the immutable source-product snapshot",
  );
  const resultScroller = allResultTable.locator("xpath=..");
  await resultScroller.scrollIntoViewIfNeeded();
  await resultScroller.evaluate(element => { element.scrollLeft = 0; });
  await page.screenshot({ path: compactScreenshotPath, fullPage: false });
  await resultScroller.evaluate(element => { element.scrollLeft = element.scrollWidth; });
  await page.screenshot({ path: resultRightScreenshotPath, fullPage: false });
  await resultScroller.evaluate(element => { element.scrollLeft = 0; });

  await selectSplitWorkspaceTab(drawer, "合同产品");
  await sourceSplitButton.click();
  const unchangedPicker = page.getByRole("dialog", { name: "选择拆单产品", exact: true });
  await unchangedPicker.waitFor();
  const unchangedConfirm = unchangedPicker.getByRole("button", { name: "确认拆单（2）", exact: true });
  await Promise.all([
    page.waitForResponse(isSplitSaveResponse),
    unchangedConfirm.click(),
  ]);
  await unchangedPicker.waitFor({ state: "detached" });
  await sourceSplitButton.waitFor();
  await page.waitForTimeout(120);
  assert.equal(
    await detailFooter.getByRole("button", { name: "锁定拆单结果", exact: true }).isEnabled(),
    true,
    "confirming unchanged split products must leave the split lock action available",
  );
  assert.equal(
    await workflow.getByRole("tab", { name: /合同$/ }).isEnabled(),
    true,
    "confirming unchanged split products must not lock workflow navigation",
  );
  assert.equal(
    writes.filter((write) => write.payload.action === "save_split_products").length,
    2,
    "each explicit split confirmation must issue one save and no duplicates",
  );

  const twoKindSplitRows = clone(persistedContract.splitProductLines);
  replacePersistedSplitRows(makeTenKindSplitFixture(twoKindSplitRows));
  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await page.reload({ waitUntil: "load" });
  await waitUntilReady(page);
  drawer = await openContractDrawer(page);
  await assertTenKindSplitButton(drawer);

  replacePersistedSplitRows(twoKindSplitRows);
  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await page.reload({ waitUntil: "load" });
  await waitUntilReady(page);
  drawer = await openContractDrawer(page);

  await selectWorkflowStage(drawer, "合同");
  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  const editableSourceName = drawer.locator(`input[value="${contractProductA.productName}"]`);
  await editableSourceName.waitFor();
  const editableSourceRow = editableSourceName.locator("xpath=ancestor::tr");
  await editableSourceRow.getByRole("button", { name: "删除产品", exact: true }).click();
  assert.equal(
    await drawer.locator(`input[value="${contractProductA.productName}"]`).count(),
    0,
    "editing the contract must remove product A from the product table",
  );

  const contractSaveResponse = page.waitForResponse(isContractPutResponse);
  await drawer.getByRole("button", { name: "保存", exact: true }).click();
  await contractSaveResponse;
  await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();

  const contractWrite = writes.find((write) => !write.payload.action);
  assert.ok(contractWrite, "deleting product A must save the edited contract");
  assert.deepEqual(
    contractWrite.payload.productLines.map((line) => line.id),
    [contractProductB.id],
    "the contract update must retain product B only",
  );
  assert.equal(persistedContract.contractLocked, false, "deleting a source product must not change the unlocked state");
  assert.equal(persistedContract.splitProductLines.length, 2, "the server mock must preserve split results omitted by contract editing");
  assert.ok(persistedContract.splitProductLines.every(line => line.sourceContractLineId === contractProductA.id));
  assert.ok(persistedContract.splitProductLines.every(line => line.sourceGroup === "other"));

  await assertOrphanVisible(drawer);

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  drawer = await openContractDrawer(page);
  await assertOrphanVisible(drawer);

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await page.reload({ waitUntil: "load" });
  await waitUntilReady(page);
  drawer = await openContractDrawer(page);
  await assertOrphanVisible(drawer);
  await page.screenshot({ path: screenshotPath, fullPage: false });

  assert.equal(
    persistedContract.splitProductLines[0].sourceContractLineSnapshot?.productName,
    contractProductA.productName,
    "refreshing must retain the deleted source product snapshot",
  );
  const splitLockResult = await assertSplitLockWorkflow(page, drawer);
  drawer = splitLockResult.drawer;
  assert.deepEqual(problems, [], "the orphan split flow must not emit browser or request errors");

  console.log(JSON.stringify({
    ok: true,
    viewport,
    splitWrites: writes.filter((write) => write.payload.action === "save_split_products").length,
    splitLockWrites: writes.filter((write) => write.payload.action === "lock_split_products").length,
    splitUnlockWrites: writes.filter((write) => write.payload.action === "unlock_split_products").length,
    contractWrites: writes.filter((write) => !write.payload.action).length,
    sourceContractLineId: persistedContract.splitProductLines[0].sourceContractLineId,
    sourceGroup: persistedContract.splitProductLines[0].sourceGroup,
    survivedReopen: true,
    survivedReload: true,
    splitWorkspaceTabs: true,
    operationGeometry,
    compactScreenshotPath,
    resultRightScreenshotPath,
    screenshotPath,
    splitLockScreenshotPath,
    splitDeleteScreenshotPath,
    splitLockGeometry: splitLockResult.geometry,
  }));
} finally {
  await browser.close();
}

function makeContract() {
  const contractDetails = {
    contractNo: "HT-SPLIT-ORPHAN-001",
    buyerType: "终端用户",
    buyerSourceId: customer.id,
    buyerName: customer.fullName,
    buyerBusinessInfo: clone(customer),
    sellerBusinessInfo: clone(company),
    productLines: [clone(contractProductA), clone(contractProductB)],
    attachments: [],
    warrantyStatus: "无",
    amountUppercase: "人民币壹万陆仟元整",
    amountUppercaseReviewed: true,
    payment: { mode: "standard", advancePercent: 30 },
    splitProductLines: [],
    delivery: { address: "杭州市拆单回归交付路 1 号", standardLeadDays: 20 },
    clauses: {
      quality: "按合同约定执行",
      invoice: "按合同约定开具",
      custodySignoff: "按合同约定签收",
      ownershipTransfer: "按合同约定交接",
      breach: "按合同约定承担",
      forceMajeure: "按合同约定处理",
      dispute: "协商解决",
      other: "无",
    },
  };
  return {
    id: "CRM-CONTRACT-SPLIT-001",
    contractId: "CRM-CONTRACT-SPLIT-001",
    opportunityId: opportunity.id,
    opportunityName: opportunity.name,
    contractSource: "绑定商机",
    name: opportunity.name,
    customerId: customer.id,
    customerName: customer.shortName,
    customerFullName: customer.fullName,
    customerBusinessInfo: clone(customer),
    contractNo: contractDetails.contractNo,
    contractType: "标准合同",
    signingCompany: company.companyName,
    sellerName: company.companyName,
    buyerName: customer.fullName,
    signingDate: "2099-01-01",
    contractAmount: 16000,
    projectTotalAmount: 16000,
    productCount: 2,
    owner: opportunity.owner,
    ownerUserId: opportunity.ownerUserId,
    businessUserName: opportunity.businessUserName,
    businessUserId: opportunity.businessUserId,
    contractWorkflowStage: "合同",
    contractStage: "合同",
    contractLocked: false,
    contractLockedAt: "",
    contractLockedBy: "",
    contractLockedByName: "",
    splitLocked: false,
    splitLockedAt: "",
    splitLockedBy: "",
    splitLockedByName: "",
    status: "已签订",
    canEdit: true,
    canUnlockSplit: true,
    contractDetails,
    details: clone(contractDetails),
    auxiliaryExpenses: [],
    splitProductLines: [],
    contractAttachment: [],
    updatedAt: revisionText(),
  };
}

async function installSplitRegressionMocks(page) {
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
      items: clone(items),
      total: items.length,
      page: Number(url.searchParams.get("page") || 1),
      pageSize: Number(url.searchParams.get("pageSize") || 20),
      totalPages: 1,
    });

    if (resource === "permissions/current" && method === "GET") {
      return respond({ ok: true, canAccessCrm: true, canManageCrm: true, permission: "admin" });
    }
    if (resource === "contracts" && method === "GET") return respond(paged([persistedContract]));
    if (resource === `contracts/${persistedContract.id}` && method === "GET") {
      return respond({ ok: true, item: clone(persistedContract) });
    }
    if (resource === `contracts/${persistedContract.id}` && method === "PUT") {
      const payload = request.postDataJSON() || {};
      const write = {
        payload: clone(payload),
        contractLockedAtRequest: persistedContract.contractLocked === true,
        splitLockedAtRequest: persistedContract.splitLocked === true,
      };
      writes.push(write);
      if (payload.action === "save_split_products" && persistedContract.splitLocked) {
        return respond({ ok: false, error: "拆单结果已锁定，请先解除锁定", code: "SPLIT_PRODUCTS_LOCKED" }, 409);
      }
      if (payload.action === "lock_split_products" && persistedContract.splitLocked) {
        return respond({ ok: false, error: "拆单结果已经锁定", code: "SPLIT_PRODUCTS_LOCKED" }, 409);
      }
      if (payload.action === "unlock_split_products" && !persistedContract.splitLocked) {
        return respond({ ok: false, error: "拆单结果当前未锁定", code: "SPLIT_PRODUCTS_NOT_LOCKED" }, 409);
      }
      if (payload.action === "save_split_products" && splitSaveGate) {
        splitSaveGate.markStarted();
        await splitSaveGate.wait;
      }
      if (payload.action === "save_split_products" && splitSaveFailure) {
        const error = splitSaveFailure;
        splitSaveFailure = '';
        return respond({ ok: false, error, code: "SPLIT_PRODUCTS_SAVE_FAILED" }, 500);
      }
      if (["lock_split_products", "unlock_split_products"].includes(payload.action) && splitWorkflowGate) {
        splitWorkflowGate.markStarted();
        await splitWorkflowGate.wait;
      }
      if (payload.action === "save_split_products") applySplitUpdate(payload);
      else if (payload.action === "lock_split_products") applySplitLock(payload);
      else if (payload.action === "unlock_split_products") applySplitUnlock(payload);
      else if (payload.action === "lock_contract") applyOrderLock(payload);
      else if (payload.action === "unlock_contract") applyOrderUnlock();
      else applyContractUpdate(payload);
      return respond({ ok: true, item: clone(persistedContract) });
    }
    if (resource === "products" && method === "GET") {
      return respond({
        ...paged([splitCatalogProduct, splitCatalogProductB]),
        categoriesA: [splitCatalogProduct.categoryA],
        categoriesB: [splitCatalogProduct.categoryB],
        productDomains: [splitCatalogProduct.productDomain],
      });
    }
    if (resource === "opportunities" && method === "GET") return respond(paged([opportunity]));
    if (resource === `opportunities/${opportunity.id}` && method === "GET") {
      return respond({ ok: true, item: clone(opportunity), products: [] });
    }
    if (resource === `opportunities/${opportunity.id}/solution-products` && method === "GET") {
      return respond({ ok: true, items: [] });
    }
    if (resource === "customers" && method === "GET") return respond({ ...paged([customer]), filterOptions: {} });
    if (resource === `customers/${customer.id}` && method === "GET") return respond({ ok: true, item: clone(customer) });
    if (resource === "dealers" && method === "GET") return respond({ ok: true, items: [] });
    if (resource === "company-entities" && method === "GET") return respond({ ok: true, items: [clone(company)] });
    if (resource === "directory/employees" && method === "GET") {
      return respond({ ok: true, items: [{ userId: opportunity.ownerUserId, name: opportunity.owner, departments: [] }] });
    }
    return respond({ ok: true, item: null, items: [], total: 0, page: 1, pageSize: 20, totalPages: 1 });
  });
}

function applySplitUpdate(payload) {
  const productIds = new Set(persistedContract.contractDetails.productLines.map((line) => String(line.id)));
  const splitProductLines = reconcileSplitRows(payload.splitProductLines, productIds);
  const contractDetails = {
    ...clone(persistedContract.contractDetails),
    splitProductLines: clone(splitProductLines),
  };
  persistedContract = {
    ...persistedContract,
    contractWorkflowStage: "拆单",
    contractStage: "拆单",
    splitProductLines,
    contractDetails,
    details: clone(contractDetails),
    updatedAt: nextRevision(),
  };
}

function applySplitLock() {
  const lockedAt = "2099-01-01T10:00:00+08:00";
  const splitProductLines = materializeContractFallbackRows();
  const contractDetails = {
    ...clone(persistedContract.contractDetails),
    splitProductLines: clone(splitProductLines),
  };
  persistedContract = {
    ...persistedContract,
    contractWorkflowStage: "拆单",
    contractStage: "拆单",
    splitProductLines,
    contractDetails,
    details: clone(contractDetails),
    splitLocked: true,
    splitLockedAt: lockedAt,
    splitLockedBy: "split-admin-user",
    splitLockedByName: "拆单回归管理员",
    updatedAt: nextRevision(),
  };
}

function materializeContractFallbackRows() {
  const contractProducts = Array.isArray(persistedContract.contractDetails?.productLines)
    ? persistedContract.contractDetails.productLines
    : [];
  const rows = clone(persistedContract.splitProductLines || []);
  const representedSourceIds = new Set(rows
    .map(line => String(line?.sourceContractLineId || "").trim())
    .filter(Boolean));

  contractProducts.forEach((line, index) => {
    const sourceId = String(line?.id || "").trim();
    if (!sourceId || representedSourceIds.has(sourceId)) return;
    rows.push({
      id: `contract-fallback-${sourceId || index}`,
      sourceContractLineId: sourceId,
      sourceGroup: "contract",
      sourceContractLineSnapshot: clone(line),
      sourceContractProductName: line?.productName || "",
      sourceContractProductSpecModel: line?.specModel || "",
      sourceContractProductUnit: line?.unit || "",
      isContractFallback: true,
      productId: line?.productId || "",
      kingdeeCode: line?.kingdeeCode || line?.productCode || "",
      productName: line?.productName || "",
      specModel: line?.specModel || "",
      brandModel: line?.brandModel || "",
      unit: line?.unit || "",
      perUnitQuantity: 1,
      quantity: line?.quantity,
      remark: line?.remark || "",
    });
    representedSourceIds.add(sourceId);
  });

  const productIds = new Set(contractProducts.map(line => String(line?.id || "")).filter(Boolean));
  return reconcileSplitRows(rows, productIds);
}

function applySplitUnlock() {
  const contractProductIds = new Set(
    (persistedContract.contractDetails?.productLines || [])
      .map(line => String(line?.id || "").trim())
      .filter(Boolean),
  );
  const splitProductLines = (persistedContract.splitProductLines || []).flatMap((line) => {
    if (line?.isContractFallback !== true) return [clone(line)];
    const sourceId = String(line?.sourceContractLineId || "").trim();
    if (sourceId && contractProductIds.has(sourceId)) return [];
    const { isContractFallback: _discardedFallbackMarker, ...orphanedLine } = clone(line);
    return [{ ...orphanedLine, sourceGroup: "other" }];
  });
  const contractDetails = {
    ...clone(persistedContract.contractDetails),
    splitProductLines: clone(splitProductLines),
  };
  persistedContract = {
    ...persistedContract,
    splitProductLines,
    contractDetails,
    details: clone(contractDetails),
    splitLocked: false,
    splitLockedAt: "",
    splitLockedBy: "",
    splitLockedByName: "",
    updatedAt: nextRevision(),
  };
}

function applyOrderLock(payload) {
  applyContractUpdate(payload);
  persistedContract = {
    ...persistedContract,
    contractLocked: true,
    contractLockedAt: "2099-01-01T08:30:00+08:00",
    contractLockedBy: "order-admin-user",
    contractLockedByName: "订单回归管理员",
    updatedAt: nextRevision(),
  };
}

function applyOrderUnlock() {
  persistedContract = {
    ...persistedContract,
    contractLocked: false,
    contractLockedAt: "",
    contractLockedBy: "",
    contractLockedByName: "",
    updatedAt: nextRevision(),
  };
}

function assertIndependentLockTransitions() {
  const originalContract = clone(persistedContract);
  const originalRevision = revision;
  const orderLock = {
    contractLocked: true,
    contractLockedAt: "2099-01-01T08:30:00+08:00",
    contractLockedBy: "order-admin-user",
    contractLockedByName: "订单回归管理员",
  };

  try {
    persistedContract = { ...persistedContract, ...orderLock };
    applyContractUpdate({ contractDetails: clone(persistedContract.contractDetails) });
    assert.deepEqual(
      orderLockMetadata(persistedContract),
      orderLock,
      "saving ordinary order fields must preserve all existing order lock metadata",
    );

    applySplitUpdate({ splitProductLines: clone(persistedContract.splitProductLines) });
    assert.deepEqual(
      orderLockMetadata(persistedContract),
      orderLock,
      "saving split products on a locked order must preserve all order lock metadata",
    );

    applySplitLock();
    assert.deepEqual(
      orderLockMetadata(persistedContract),
      orderLock,
      "locking split products on a locked order must preserve all order lock metadata",
    );
    applySplitUnlock();
    assert.equal(persistedContract.splitLocked, false, "unlocking a doubly locked record must clear only the split lock");
    assert.deepEqual(
      orderLockMetadata(persistedContract),
      orderLock,
      "unlocking split products on a doubly locked record must preserve all order lock metadata",
    );
  } finally {
    persistedContract = originalContract;
    revision = originalRevision;
  }
}

function orderLockMetadata(record) {
  return {
    contractLocked: record.contractLocked,
    contractLockedAt: record.contractLockedAt,
    contractLockedBy: record.contractLockedBy,
    contractLockedByName: record.contractLockedByName,
  };
}

function applyContractUpdate(payload) {
  const incomingDetails = payload.contractDetails && typeof payload.contractDetails === "object"
    ? clone(payload.contractDetails)
    : {};
  const productLines = Array.isArray(payload.productLines)
    ? clone(payload.productLines)
    : (Array.isArray(incomingDetails.productLines) ? incomingDetails.productLines : []);
  const productIds = new Set(productLines.map((line) => String(line?.id || "")).filter(Boolean));
  const splitProductLines = persistedContract.splitLocked
    ? clone(persistedContract.splitProductLines)
    : reconcileSplitRows(persistedContract.splitProductLines, productIds);
  const contractDetails = {
    ...clone(persistedContract.contractDetails),
    ...incomingDetails,
    productLines: clone(productLines),
    splitProductLines: clone(splitProductLines),
  };
  persistedContract = {
    ...persistedContract,
    name: payload.projectName || persistedContract.name,
    customerId: payload.customerId || persistedContract.customerId,
    customerName: payload.customerName || persistedContract.customerName,
    customerBusinessInfo: clone(payload.customerBusinessInfo || persistedContract.customerBusinessInfo),
    owner: payload.owner || persistedContract.owner,
    ownerUserId: payload.ownerUserId || persistedContract.ownerUserId,
    businessUserName: payload.businessUserName || persistedContract.businessUserName,
    businessUserId: payload.businessUserId || persistedContract.businessUserId,
    contractNo: payload.contractNo || persistedContract.contractNo,
    contractType: payload.contractType || persistedContract.contractType,
    signingCompany: payload.sellerName || persistedContract.signingCompany,
    sellerName: payload.sellerName || persistedContract.sellerName,
    signingDate: payload.signingDate || persistedContract.signingDate,
    contractAmount: Number(payload.contractAmount ?? persistedContract.contractAmount),
    projectTotalAmount: Number(payload.projectTotalAmount ?? persistedContract.projectTotalAmount),
    productCount: productLines.length,
    splitProductLines,
    contractDetails,
    details: clone(contractDetails),
    auxiliaryExpenses: clone(payload.auxiliaryExpenses || persistedContract.auxiliaryExpenses),
    updatedAt: nextRevision(),
  };
}

function reconcileSplitRows(rows, productIds) {
  return (Array.isArray(rows) ? rows : []).map((line) => {
    const orphaned = !productIds.has(String(line?.sourceContractLineId || ""));
    return {
      id: line.id,
      sourceContractLineId: line.sourceContractLineId,
      sourceGroup: orphaned ? "other" : "contract",
      sourceContractLineSnapshot: clone(line.sourceContractLineSnapshot || {}),
      sourceContractProductName: line.sourceContractProductName || "",
      sourceContractProductSpecModel: line.sourceContractProductSpecModel || "",
      sourceContractProductUnit: line.sourceContractProductUnit || "",
      isContractFallback: line.isContractFallback === true,
      productId: line.productId,
      kingdeeCode: line.kingdeeCode || "",
      productName: line.productName || "",
      specModel: line.specModel || "",
      brandModel: line.brandModel || "",
      unit: line.unit || "",
      perUnitQuantity: line.perUnitQuantity,
      quantity: line.quantity,
      remark: line.remark || "",
    };
  });
}

function replacePersistedSplitRows(rows) {
  const splitProductLines = clone(rows);
  const contractDetails = {
    ...clone(persistedContract.contractDetails),
    splitProductLines: clone(splitProductLines),
  };
  persistedContract = {
    ...persistedContract,
    splitProductLines,
    contractDetails,
    details: clone(contractDetails),
  };
}

function makeTenKindSplitFixture(baseRows) {
  assert.equal(baseRows.length, 2, "the two-kind baseline must exist before exercising the two-digit count");
  const sourceSnapshot = clone(baseRows[0].sourceContractLineSnapshot || contractProductA);
  const sourceFields = {
    sourceContractLineId: contractProductA.id,
    sourceGroup: "contract",
    sourceContractLineSnapshot: sourceSnapshot,
    sourceContractProductName: contractProductA.productName,
    sourceContractProductSpecModel: contractProductA.specModel,
    sourceContractProductUnit: contractProductA.unit,
    perUnitQuantity: 1,
    quantity: contractProductA.quantity,
    remark: "两位数拆单计数回归",
  };
  const distinctProductRows = Array.from({ length: 7 }, (_, index) => ({
    ...clone(sourceFields),
    id: `SPLIT-COUNT-DISTINCT-${index + 3}`,
    productId: `CATALOG-SPLIT-PART-${String(index + 3).padStart(3, "0")}`,
    kingdeeCode: `KD-SPLIT-PART-${String(index + 3).padStart(3, "0")}`,
    productName: `拆单计数组件 ${index + 3}`,
    specModel: `SPLIT-COUNT-${String(index + 3).padStart(2, "0")}`,
    brandModel: "迈杰",
    unit: "件",
  }));
  const duplicateProductIdRow = {
    ...clone(sourceFields),
    id: "SPLIT-COUNT-DUPLICATE-PRODUCT-ID",
    productId: baseRows[0].productId,
    kingdeeCode: "KD-DUPLICATE-ID-DIFFERENT-DETAILS",
    productName: "相同产品 ID 的另一行",
    specModel: "DUPLICATE-ID",
    brandModel: "不同品牌",
    unit: "台",
  };
  const legacyCombinationRow = {
    ...clone(sourceFields),
    id: "SPLIT-COUNT-LEGACY-PRIMARY",
    kingdeeCode: "KD-LEGACY-COUNT",
    productName: "旧版无 ID 拆单件",
    specModel: "LEGACY-COUNT-01",
    brandModel: "迈杰",
    unit: "件",
  };
  const legacyCombinationDuplicate = {
    ...clone(legacyCombinationRow),
    id: "SPLIT-COUNT-LEGACY-DUPLICATE",
    kingdeeCode: " kd-legacy-count ",
    productName: " 旧版无 id 拆单件 ",
    specModel: " legacy-count-01 ",
    brandModel: " 迈杰 ",
    unit: " 件 ",
  };
  const otherContractProductRow = {
    ...clone(sourceFields),
    id: "SPLIT-COUNT-OTHER-CONTRACT-PRODUCT-LEGACY",
    sourceContractLineId: contractProductB.id,
    sourceContractLineSnapshot: clone(contractProductB),
    sourceContractProductName: contractProductB.productName,
    sourceContractProductSpecModel: contractProductB.specModel,
    sourceContractProductUnit: contractProductB.unit,
    kingdeeCode: "KD-LEGACY-OTHER-SOURCE",
    productName: "另一合同产品旧版拆单件",
    specModel: "LEGACY-OTHER-SOURCE-01",
    brandModel: "迈杰",
    unit: "件",
  };
  const otherContractProductDuplicate = {
    ...clone(otherContractProductRow),
    id: "SPLIT-COUNT-OTHER-CONTRACT-PRODUCT-LEGACY-DUPLICATE",
    kingdeeCode: " kd-legacy-other-source ",
    productName: " 另一合同产品旧版拆单件 ",
    specModel: " legacy-other-source-01 ",
    brandModel: " 迈杰 ",
    unit: " 件 ",
  };
  const orphanRow = {
    ...clone(sourceFields),
    id: "SPLIT-COUNT-ORPHAN",
    sourceContractLineId: "DELETED-CONTRACT-LINE",
    sourceGroup: "other",
    sourceContractLineSnapshot: { id: "DELETED-CONTRACT-LINE", productName: "已删除合同产品" },
    sourceContractProductName: "已删除合同产品",
    sourceContractProductSpecModel: "ORPHAN-SOURCE-01",
    sourceContractProductUnit: "件",
    productId: "CATALOG-SPLIT-PART-ORPHAN",
    kingdeeCode: "KD-SPLIT-ORPHAN",
    productName: "孤儿拆单件",
    specModel: "ORPHAN-01",
    brandModel: "迈杰",
    unit: "件",
  };
  const secondOrphanRow = {
    ...clone(orphanRow),
    id: "SPLIT-COUNT-ORPHAN-SECOND-SOURCE",
    sourceContractLineId: "DELETED-CONTRACT-LINE-SECOND",
    sourceContractLineSnapshot: { id: "DELETED-CONTRACT-LINE-SECOND", productName: "另一个已删除合同产品" },
    sourceContractProductName: "另一个已删除合同产品",
    productId: "CATALOG-SPLIT-PART-ORPHAN-SECOND",
    kingdeeCode: "KD-SPLIT-ORPHAN-SECOND",
    productName: "第二个孤儿拆单件",
    specModel: "ORPHAN-02",
  };

  return [
    ...clone(baseRows),
    ...distinctProductRows,
    duplicateProductIdRow,
    legacyCombinationRow,
    legacyCombinationDuplicate,
    otherContractProductRow,
    otherContractProductDuplicate,
    orphanRow,
    secondOrphanRow,
  ];
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
}

async function openContractDrawer(page) {
  const row = page.getByRole("row", { name: `打开订单 ${opportunity.name} 详情`, exact: true });
  await row.waitFor();
  await row.click();
  const drawer = page.getByRole("dialog", { name: opportunity.name, exact: true });
  await drawer.waitFor();
  const contractTabs = drawer.getByRole("tablist", { name: "合同信息页签", exact: true });
  await contractTabs.waitFor();
  assert.equal(
    await contractTabs.getByRole("tab", { name: "基础信息", exact: true }).getAttribute("aria-selected"),
    "true",
    "opening a contract must default to basic information",
  );
  await drawer.getByRole("heading", { name: "合同信息", exact: true }).first().waitFor();
  return drawer;
}

async function selectWorkflowStage(drawer, label) {
  const tablist = drawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  const tab = tablist.getByRole("tab", { name: new RegExp(`${escapeRegex(label)}$`) });
  await tab.waitFor();
  await tab.click();
  return tab;
}

function splitWorkspaceKey(label) {
  return label === "合同产品" ? "contract-products" : "split-results";
}

function splitWorkspaceTab(drawer, label) {
  return drawer
    .getByRole("tablist", { name: "拆单视图", exact: true })
    .getByRole("tab", { name: label, exact: true });
}

function splitWorkspacePanel(drawer, label) {
  return drawer.locator(`[data-ai-split-workspace-panel="${splitWorkspaceKey(label)}"]`);
}

async function assertSplitWorkspaceSelection(drawer, label) {
  const tablist = drawer.getByRole("tablist", { name: "拆单视图", exact: true });
  const selectedTab = splitWorkspaceTab(drawer, label);
  const otherLabel = label === "合同产品" ? "拆单结果" : "合同产品";
  const otherTab = splitWorkspaceTab(drawer, otherLabel);
  const selectedPanel = splitWorkspacePanel(drawer, label);
  const otherPanel = splitWorkspacePanel(drawer, otherLabel);
  await selectedPanel.waitFor();
  await otherPanel.waitFor({ state: "hidden" });
  assert.equal(await selectedTab.getAttribute("aria-selected"), "true", `${label} must be the selected split workspace tab`);
  assert.equal(await otherTab.getAttribute("aria-selected"), "false", `${otherLabel} must be unselected while ${label} is active`);
  assert.equal(await selectedTab.getAttribute("tabindex"), "0", `${label} must be the roving tab stop`);
  assert.equal(await otherTab.getAttribute("tabindex"), "-1", `${otherLabel} must leave the roving tab stop`);
  assert.equal(await tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, "exactly one split workspace tab must be selected");
}

async function selectSplitWorkspaceTab(drawer, label) {
  const tab = splitWorkspaceTab(drawer, label);
  await tab.waitFor();
  await tab.click();
  await assertSplitWorkspaceSelection(drawer, label);
  return tab;
}

async function openContractProductTable(drawer) {
  await selectSplitWorkspaceTab(drawer, "合同产品");
  const table = drawer.getByRole("table", { name: "合同产品", exact: true });
  await table.waitFor();
  return table;
}

async function openSplitResultTable(drawer) {
  await selectSplitWorkspaceTab(drawer, "拆单结果");
  const table = drawer.getByRole("table", { name: "拆单结果", exact: true });
  await table.waitFor();
  return table;
}

async function assertSplitWorkspaceTabs(page, drawer) {
  const tablist = drawer.getByRole("tablist", { name: "拆单视图", exact: true });
  const contractTab = splitWorkspaceTab(drawer, "合同产品");
  const resultTab = splitWorkspaceTab(drawer, "拆单结果");
  const contractPanel = splitWorkspacePanel(drawer, "合同产品");
  const resultPanel = splitWorkspacePanel(drawer, "拆单结果");
  await tablist.waitFor();

  assert.equal(await tablist.getAttribute("aria-orientation"), "horizontal");
  assert.equal(await tablist.getByRole("tab").count(), 2, "the split workspace must expose exactly two tabs");
  for (const [label, tab, panel] of [
    ["contract products", contractTab, contractPanel],
    ["split results", resultTab, resultPanel],
  ]) {
    const [tabId, panelId] = await Promise.all([tab.getAttribute("id"), panel.getAttribute("id")]);
    assert.ok(tabId, `${label} tab must have an id`);
    assert.ok(panelId, `${label} panel must have an id`);
    assert.equal(await tab.getAttribute("aria-controls"), panelId, `${label} tab must control its panel`);
    assert.equal(await panel.getAttribute("aria-labelledby"), tabId, `${label} panel must be labelled by its tab`);
  }

  await assertSplitWorkspaceSelection(drawer, "合同产品");
  assert.equal(await drawer.getByRole("table", { name: "合同产品", exact: true }).count(), 1, "contract products must be visible by default");
  assert.equal(await drawer.getByRole("table", { name: "拆单结果", exact: true }).count(), 0, "split results must be hidden by default");

  await contractTab.focus();
  await page.keyboard.press("ArrowRight");
  await assertSplitWorkspaceSelection(drawer, "拆单结果");
  assert.equal(await resultTab.evaluate(element => element === document.activeElement), true, "ArrowRight must focus split results");
  await page.keyboard.press("Home");
  await assertSplitWorkspaceSelection(drawer, "合同产品");
  assert.equal(await contractTab.evaluate(element => element === document.activeElement), true, "Home must focus contract products");
  await page.keyboard.press("End");
  await assertSplitWorkspaceSelection(drawer, "拆单结果");
  assert.equal(await resultTab.evaluate(element => element === document.activeElement), true, "End must focus split results");
  await page.keyboard.press("ArrowLeft");
  await assertSplitWorkspaceSelection(drawer, "合同产品");
  assert.equal(await contractTab.evaluate(element => element === document.activeElement), true, "ArrowLeft must focus contract products");
}

async function assertContractFallbackRow(resultTable, product, context) {
  const row = resultTable.locator("tbody tr").filter({ hasText: product.productName });
  await row.waitFor();
  assert.equal(await row.count(), 1, `${context} must show product ${product.productName} as one fallback row`);
  assert.ok(
    await row.getByText(product.productName, { exact: true }).count() >= 1,
    `${context} must carry the unsplit contract product name into the result grid`,
  );
  await row.getByText(product.kingdeeCode, { exact: true }).waitFor();
  await row.getByText(product.specModel, { exact: true }).waitFor();
  assert.equal(
    await row.getByLabel(`${product.productName}实际数量`, { exact: true }).count(),
    0,
    `${context} fallback row must not expose an actual-quantity editor`,
  );
  assert.equal(
    await row.getByLabel(`${product.productName}备注`, { exact: true }).count(),
    0,
    `${context} fallback row must not expose a remark editor`,
  );
  assert.equal(
    await row.getByRole("spinbutton").count(),
    0,
    `${context} fallback row must not contain any numeric editor`,
  );
  assert.equal(
    await row.getByRole("textbox").count(),
    0,
    `${context} fallback row must not contain any text editor`,
  );
  assert.equal(
    await row.getByRole("button", { name: /^删除拆单产品/ }).count(),
    0,
    `${context} fallback row must not expose a split-result delete action`,
  );
  const splitAction = row.getByRole("button", { name: `拆单${product.productName}`, exact: true });
  assert.equal(await splitAction.count(), 1, `${context} fallback row must retain one direct split action`);
  assert.equal(await splitAction.isEnabled(), true, `${context} fallback split action must remain usable`);
}

async function assertOrphanVisible(drawer) {
  await selectWorkflowStage(drawer, "拆单");
  assert.equal(
    await drawer.getByRole("tablist", { name: "拆单产品分类", exact: true }).count(),
    0,
    "orphan split rows must remain visible without a category rail",
  );
  const resultTable = await openSplitResultTable(drawer);
  const row = resultTable.getByRole("row").filter({ hasText: splitCatalogProduct.label });
  const rowB = resultTable.getByRole("row").filter({ hasText: splitCatalogProductB.label });
  await row.waitFor();
  await rowB.waitFor();
  const sourceCell = resultTable.locator('tbody th[scope="rowgroup"]').filter({ hasText: "非合同新增产品" });
  await sourceCell.waitFor();
  assert.equal(await sourceCell.count(), 1, "all non-contract rows must use one shared source cell");
  assert.equal(await sourceCell.evaluate(element => element.rowSpan), 2, "all non-contract rows must remain merged");
  assert.equal(await resultTable.getByText("原归属已移至其他", { exact: true }).count(), 0);
  assert.equal(await resultTable.getByText(contractProductA.productName, { exact: true }).count(), 0);
  assert.equal(await resultTable.getByText(splitCatalogProduct.label, { exact: true }).count(), 1);
  assert.equal(await resultTable.getByText(splitCatalogProductB.label, { exact: true }).count(), 1);
  await assertContractFallbackRow(resultTable, contractProductB, "the combined orphan result view");
  assert.equal(
    await resultTable.locator("tbody tr").count(),
    3,
    "the combined table must show product B's fallback row together with both orphan rows",
  );
}

async function assertSplitLockWorkflow(page, initialDrawer) {
  let drawer = initialDrawer;
  await selectWorkflowStage(drawer, "合同");
  const orderFooter = drawer.locator("[data-sales-order-detail-footer]");
  await orderFooter.getByRole("button", { name: "编辑", exact: true }).click();
  const amountReviewButton = drawer.getByRole("button", { name: "审核", exact: true });
  if (await amountReviewButton.count()) await amountReviewButton.click();
  const initialOrderLockResponsePromise = page.waitForResponse(isOrderLockResponse);
  await orderFooter.getByRole("button", { name: "锁定", exact: true }).click();
  assert.equal((await initialOrderLockResponsePromise).ok(), true, "locking the order must succeed before split locking begins");
  assert.equal(persistedContract.contractLocked, true, "the order lock must persist independently");
  assert.equal(persistedContract.splitLocked, false, "locking the order must not lock split results");

  await selectWorkflowStage(drawer, "拆单");
  const orderLockedContractTable = await openContractProductTable(drawer);
  const orderLockedSplitAction = orderLockedContractTable.getByRole("button", { name: /^拆单/ }).first();
  await orderLockedSplitAction.waitFor();
  assert.equal(await orderLockedSplitAction.isEnabled(), true, "an order lock must not disable product splitting");

  const detailFooter = drawer.locator("[data-sales-order-detail-footer]");
  const lockTrigger = detailFooter.getByRole("button", { name: "锁定拆单结果", exact: true });
  await lockTrigger.waitFor();
  assert.equal(await lockTrigger.isEnabled(), true, "an order lock must not disable the independent split-lock action");

  await selectWorkflowStage(drawer, "合同");
  const initiallyLockedContractStage = drawer.locator('[data-workflow-stage="contract"]');
  await initiallyLockedContractStage.getByText("已完成", { exact: true }).waitFor();
  await initiallyLockedContractStage.getByText("已锁定", { exact: true }).waitFor();
  const initialOrderUnlockResponsePromise = page.waitForResponse(isOrderUnlockResponse);
  await orderFooter.getByRole("button", { name: "解锁合同", exact: true }).click();
  assert.equal((await initialOrderUnlockResponsePromise).ok(), true, "the order must unlock independently before split locking");
  assert.equal(persistedContract.contractLocked, false, "order unlocking must clear only the order lock");
  assert.equal(persistedContract.splitLocked, false, "order unlocking must leave the independently unlocked split unchanged");
  await orderFooter.getByRole("button", { name: "取消", exact: true }).click();
  await selectWorkflowStage(drawer, "拆单");

  const [footerBox, lockButtonBox] = await Promise.all([
    detailFooter.boundingBox(),
    lockTrigger.boundingBox(),
  ]);
  assert.ok(footerBox, "the split footer must have measurable geometry");
  assert.ok(lockButtonBox, "the split lock action must have measurable geometry");
  assert.ok(
    Math.abs(lockButtonBox.height - 36) <= 1,
    `the split lock action must keep the scaffold's 36px action height; received ${lockButtonBox.height}px`,
  );
  assert.ok(
    Math.abs((lockButtonBox.x + lockButtonBox.width / 2) - (footerBox.x + footerBox.width / 2)) <= 1,
    `the split lock action must be horizontally centered; footer=${JSON.stringify(footerBox)}, button=${JSON.stringify(lockButtonBox)}`,
  );
  assert.ok(
    lockButtonBox.x >= footerBox.x
      && lockButtonBox.x + lockButtonBox.width <= footerBox.x + footerBox.width
      && lockButtonBox.y >= footerBox.y
      && lockButtonBox.y + lockButtonBox.height <= footerBox.y + footerBox.height,
    `the split lock action must stay inside the footer; footer=${JSON.stringify(footerBox)}, button=${JSON.stringify(lockButtonBox)}`,
  );
  assert.equal(
    await lockTrigger.evaluate(element => (
      element.classList.contains("border-amber-300")
      && element.classList.contains("bg-amber-50")
      && element.classList.contains("text-amber-700")
    )),
    true,
    "the split lock action must use the scaffold's amber lock treatment",
  );

  const lockWritesBeforeCancel = writes.filter(write => write.payload.action === "lock_split_products").length;
  await lockTrigger.click();
  let confirmDialog = page.getByRole("alertdialog", { name: "确认锁定拆单结果", exact: true });
  await confirmDialog.waitFor();
  assert.equal(
    await confirmDialog.getByRole("button", { name: "确认锁定", exact: true }).getAttribute("data-ai-action"),
    "sales-order.split.lock.confirm",
    "the lock confirmation must expose its own stable action locator",
  );
  await confirmDialog.getByText(/锁定后，拆单产品、实际数量和备注将不可修改/).waitFor();
  const cancelLock = confirmDialog.getByRole("button", { name: "取消", exact: true });
  await page.waitForFunction(() => document.activeElement?.hasAttribute("data-split-lock-confirm-initial"));
  assert.equal(await cancelLock.evaluate(element => element === document.activeElement), true, "lock confirmation must initially focus Cancel");
  await page.keyboard.press("Escape");
  await confirmDialog.waitFor({ state: "detached" });
  assert.equal(
    writes.filter(write => write.payload.action === "lock_split_products").length,
    lockWritesBeforeCancel,
    "cancelling split locking with Escape must not write",
  );
  await page.waitForFunction(() => document.activeElement?.hasAttribute("data-split-lock-trigger"));
  assert.equal(await lockTrigger.evaluate(element => element === document.activeElement), true, "closing lock confirmation must restore focus to its trigger");

  await lockTrigger.click();
  confirmDialog = page.getByRole("alertdialog", { name: "确认锁定拆单结果", exact: true });
  await confirmDialog.waitFor();
  const preLockUpdatedAt = persistedContract.updatedAt;
  const lockWriteCount = writes.filter(write => write.payload.action === "lock_split_products").length;
  const lockGate = createRequestGate();
  splitWorkflowGate = lockGate;
  const lockResponsePromise = page.waitForResponse(isSplitLockResponse);
  try {
    const confirmLock = confirmDialog.getByRole("button", { name: "确认锁定", exact: true });
    await confirmLock.evaluate((element) => {
      element.click();
      element.click();
    });
    await lockGate.started;

    const pendingLock = confirmDialog.getByRole("button", { name: "锁定中...", exact: true });
    await pendingLock.waitFor();
    assert.equal(await confirmDialog.getAttribute("aria-busy"), "true", "the lock alertdialog must expose its pending state");
    assert.equal(await pendingLock.isDisabled(), true, "the lock confirmation must be disabled while its request is pending");
    assert.equal(await cancelLock.isDisabled(), true, "Cancel must be disabled while split locking is pending");
    assert.equal(
      writes.filter(write => write.payload.action === "lock_split_products").length,
      lockWriteCount + 1,
      "repeated split-lock confirmation must issue exactly one request",
    );
    await confirmDialog.press("Escape");
    assert.equal(await confirmDialog.isVisible(), true, "Escape must not close the alertdialog while split locking is pending");

    lockGate.release();
    const lockResponse = await lockResponsePromise;
    assert.equal(lockResponse.ok(), true, "split locking must succeed");
  } finally {
    lockGate.release();
    await lockResponsePromise.catch(() => undefined);
    if (splitWorkflowGate === lockGate) splitWorkflowGate = null;
  }
  await confirmDialog.waitFor({ state: "detached" });

  const lockWrites = writes.filter(write => write.payload.action === "lock_split_products");
  const lockWrite = lockWrites[lockWrites.length - 1];
  assert.equal(lockWrites.length, lockWriteCount + 1, "locking must persist exactly once");
  assert.equal(lockWrite.payload.updatedAt, preLockUpdatedAt, "locking must carry the latest order revision");
  assert.equal(lockWrite.contractLockedAtRequest, false, "the order must be unlocked when split locking begins");
  assert.equal(lockWrite.splitLockedAtRequest, false, "the split must be unlocked when the lock request begins");
  assert.equal(persistedContract.splitLocked, true, "the server result must persist the split lock");
  assert.equal(persistedContract.splitLockedAt, "2099-01-01T10:00:00+08:00");
  assert.equal(persistedContract.splitLockedBy, "split-admin-user");
  assert.equal(persistedContract.splitLockedByName, "拆单回归管理员");
  assert.equal(persistedContract.contractLocked, false, "locking split results must not lock the order");
  assert.equal(persistedContract.contractLockedAt, "", "split locking must not add an order lock timestamp");
  assert.equal(persistedContract.contractLockedBy, "", "split locking must not add an order lock owner");
  const materializedFallbacks = persistedContract.splitProductLines.filter(line => line.isContractFallback === true);
  assert.equal(materializedFallbacks.length, 1, "locking must materialize exactly one unsplit contract-product fallback");
  assert.equal(materializedFallbacks[0].sourceContractLineId, contractProductB.id);
  assert.equal(materializedFallbacks[0].sourceContractLineSnapshot?.productName, contractProductB.productName);
  assert.deepEqual(
    persistedContract.contractDetails.splitProductLines,
    persistedContract.splitProductLines,
    "materialized fallbacks must stay synchronized in contract details",
  );

  async function assertOrderRemainsEditable(context) {
    await selectWorkflowStage(drawer, "合同");
    const contractStage = drawer.locator('[data-workflow-stage="contract"]');
    await contractStage.getByText("进行中", { exact: true }).waitFor();
    await contractStage.getByText("未锁定", { exact: true }).waitFor();

    const footer = drawer.locator("[data-sales-order-detail-footer]");
    const editOrder = footer.getByRole("button", { name: "编辑", exact: true });
    await editOrder.waitFor();
    assert.equal(await editOrder.isEnabled(), true, `${context} must keep the order edit action enabled`);
    await editOrder.click();
    await footer.getByRole("button", { name: "保存", exact: true }).waitFor();
    await footer.getByRole("button", { name: "取消", exact: true }).click();
    await footer.getByRole("button", { name: "编辑", exact: true }).waitFor();
  }

  async function assertLockedSplitState(context, { sourcePresent = true } = {}) {
    await assertOrderRemainsEditable(context);
    await selectWorkflowStage(drawer, "拆单");
    const splitStage = drawer.locator('[data-workflow-stage="split"]');
    await splitStage.getByText("已完成", { exact: true }).waitFor();

    const contractTable = await openContractProductTable(drawer);
    const splitButtons = contractTable.getByRole("button", { name: /^拆单/ });
    if (sourcePresent) {
      assert.ok(await splitButtons.count() > 0, `${context} must retain contract-product split actions`);
      assert.equal(
        (await splitButtons.first().textContent()).trim(),
        "拆单",
        `${context} must not count a materialized fallback as a split product kind`,
      );
      for (let index = 0; index < await splitButtons.count(); index += 1) {
        assert.equal(await splitButtons.nth(index).isDisabled(), true, `${context} split actions must be disabled`);
        assert.match(
          await splitButtons.nth(index).getAttribute("title"),
          /管理员解锁后调整/,
          `${context} disabled split actions must explain how editing can be restored`,
        );
      }
    } else {
      assert.equal(await splitButtons.count(), 0, `${context} must not fabricate actions for a deleted contract product`);
    }

    const resultTable = await openSplitResultTable(drawer);
    await resultTable.locator('tbody th[scope="rowgroup"]').filter({ hasText: "非合同新增产品" }).waitFor();
    const fallbackRow = resultTable.locator("tbody tr").filter({ hasText: contractProductB.productName });
    assert.equal(await fallbackRow.count(), 1, `${context} must render the persisted fallback exactly once`);
    if (sourcePresent) {
      await fallbackRow.getByText("未拆单", { exact: true }).waitFor();
    } else {
      assert.equal(await fallbackRow.getByText("未拆单", { exact: true }).count(), 0, `${context} must treat the deleted-source fallback as non-contract data`);
    }
    assert.equal(await resultTable.getByRole("spinbutton").count(), 0, `${context} must hide quantity editors`);
    assert.equal(await resultTable.getByRole("textbox").count(), 0, `${context} must hide remark editors`);
    assert.equal(await resultTable.getByRole("button", { name: /^删除拆单产品/ }).count(), 0, `${context} must hide split-row deletion`);

    const footer = drawer.locator("[data-sales-order-detail-footer]");
    const unlockTrigger = footer.getByRole("button", { name: "解除拆单锁定", exact: true });
    await unlockTrigger.waitFor();
    assert.equal(await unlockTrigger.isEnabled(), true, `${context} must expose administrator split unlocking`);
    return unlockTrigger;
  }

  let unlockTrigger = await assertLockedSplitState("the freshly locked order");
  await page.screenshot({ path: splitLockScreenshotPath, fullPage: false });

  const renamedContractProductBName = `${contractProductB.productName}（订单改名）`;
  await selectWorkflowStage(drawer, "合同");
  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  const editableProductBName = drawer.locator(`input[value="${contractProductB.productName}"]`);
  await editableProductBName.waitFor();
  await editableProductBName.fill(renamedContractProductBName);
  const orderLockResponsePromise = page.waitForResponse(isOrderLockResponse);
  await drawer.getByRole("button", { name: "锁定", exact: true }).click();
  assert.equal((await orderLockResponsePromise).ok(), true, "the order must remain independently lockable while split results are locked");
  const orderLockWrite = writes.filter(write => write.payload.action === "lock_contract").at(-1);
  assert.ok(orderLockWrite, "locking the order must issue lock_contract");
  assert.equal(orderLockWrite.splitLockedAtRequest, true, "order locking must begin while the split remains locked");
  assert.equal(persistedContract.contractLocked, true, "order locking must set only the order lock");
  assert.equal(persistedContract.splitLocked, true, "order locking must preserve the split lock");
  assert.equal(
    persistedContract.contractDetails.productLines[0].productName,
    renamedContractProductBName,
    "locking the order must persist its edited product",
  );
  assert.equal(
    persistedContract.splitProductLines.find(line => line.isContractFallback)?.sourceContractLineSnapshot?.productName,
    contractProductB.productName,
    "renaming the order product must not rewrite the locked fallback snapshot",
  );

  await selectWorkflowStage(drawer, "合同");
  const independentlyLockedContractStage = drawer.locator('[data-workflow-stage="contract"]');
  await independentlyLockedContractStage.getByText("已完成", { exact: true }).waitFor();
  await independentlyLockedContractStage.getByText("已锁定", { exact: true }).waitFor();
  assert.equal(
    await drawer.getByRole("button", { name: "编辑", exact: true }).count(),
    0,
    "the independent order lock must hide order editing even while the split is separately locked",
  );
  const orderUnlockResponsePromise = page.waitForResponse(isOrderUnlockResponse);
  await drawer.getByRole("button", { name: "解锁合同", exact: true }).click();
  assert.equal((await orderUnlockResponsePromise).ok(), true, "the order must unlock while split results remain locked");
  const orderUnlockWrite = writes.filter(write => write.payload.action === "unlock_contract").at(-1);
  assert.ok(orderUnlockWrite, "unlocking the order must issue unlock_contract");
  assert.equal(orderUnlockWrite.splitLockedAtRequest, true, "order unlocking must begin while the split remains locked");
  assert.equal(persistedContract.contractLocked, false, "order unlocking must clear the order lock");
  assert.equal(persistedContract.splitLocked, true, "order unlocking must not clear the split lock");
  await drawer.getByRole("button", { name: "取消", exact: true }).click();

  await selectWorkflowStage(drawer, "拆单");
  const renamedContractTable = await openContractProductTable(drawer);
  await renamedContractTable.getByText(renamedContractProductBName, { exact: true }).waitFor();
  const lockedResultTable = await openSplitResultTable(drawer);
  const lockedSourceCell = lockedResultTable
    .locator('tbody th[scope="rowgroup"]')
    .filter({ hasText: contractProductB.productName });
  assert.equal(await lockedSourceCell.count(), 1, "the locked result must retain one snapshot-backed source heading");
  assert.equal(
    (await lockedSourceCell.textContent()).trim(),
    contractProductB.productName,
    "the locked result source heading must prefer its snapshot over the renamed live order product",
  );

  const splitRowsBeforeSourceDeletion = clone(persistedContract.splitProductLines);
  applyContractUpdate({
    contractDetails: {
      ...clone(persistedContract.contractDetails),
      productLines: [],
    },
  });
  assert.equal(persistedContract.contractDetails.productLines.length, 0, "the order must persist deletion of the source product");
  assert.equal(persistedContract.contractLocked, false, "updating an unlocked order must not manufacture an order lock");
  assert.equal(persistedContract.splitLocked, true, "updating the order must not clear the split lock");
  assert.deepEqual(
    persistedContract.splitProductLines,
    splitRowsBeforeSourceDeletion,
    "order updates must preserve locked split rows byte-for-byte",
  );
  const orphanedLockedFallback = persistedContract.splitProductLines.find(line => line.isContractFallback === true);
  assert.ok(orphanedLockedFallback, "deleting a source while split results are locked must retain its materialized snapshot");
  assert.equal(orphanedLockedFallback.sourceContractLineId, contractProductB.id);
  assert.equal(orphanedLockedFallback.sourceGroup, "contract", "the locked fallback snapshot must remain byte-for-byte owned by its original source until split unlocking");
  assert.equal(orphanedLockedFallback.sourceContractLineSnapshot?.productName, contractProductB.productName);

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  drawer = await openContractDrawer(page);
  unlockTrigger = await assertLockedSplitState("the reopened order", { sourcePresent: false });

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await page.reload({ waitUntil: "load" });
  await waitUntilReady(page);
  drawer = await openContractDrawer(page);
  unlockTrigger = await assertLockedSplitState("the refreshed order", { sourcePresent: false });
  const refreshedLockedResultTable = await openSplitResultTable(drawer);
  assert.equal(
    await refreshedLockedResultTable.getByText("非合同新增产品", { exact: true }).count(),
    1,
    "refreshing a locked split must retain the merged non-contract product group",
  );

  await unlockTrigger.click();
  const unlockDialog = page.getByRole("alertdialog", { name: "确认解除拆单锁定", exact: true });
  await unlockDialog.waitFor();
  assert.equal(
    await unlockDialog.getByRole("button", { name: "确认解除", exact: true }).getAttribute("data-ai-action"),
    "sales-order.split.unlock.confirm",
    "the unlock confirmation must expose a distinct stable action locator",
  );
  await unlockDialog.getByText(/解锁后可以继续调整拆单产品、实际数量和备注/).waitFor();
  const cancelUnlock = unlockDialog.getByRole("button", { name: "取消", exact: true });
  await page.waitForFunction(() => document.activeElement?.hasAttribute("data-split-lock-confirm-initial"));
  assert.equal(await cancelUnlock.evaluate(element => element === document.activeElement), true, "unlock confirmation must initially focus Cancel");

  const preUnlockUpdatedAt = persistedContract.updatedAt;
  const unlockWriteCount = writes.filter(write => write.payload.action === "unlock_split_products").length;
  const unlockGate = createRequestGate();
  splitWorkflowGate = unlockGate;
  const unlockResponsePromise = page.waitForResponse(isSplitUnlockResponse);
  try {
    const confirmUnlock = unlockDialog.getByRole("button", { name: "确认解除", exact: true });
    await confirmUnlock.evaluate((element) => {
      element.click();
      element.click();
    });
    await unlockGate.started;
    const pendingUnlock = unlockDialog.getByRole("button", { name: "解锁中...", exact: true });
    await pendingUnlock.waitFor();
    assert.equal(await unlockDialog.getAttribute("aria-busy"), "true", "the unlock alertdialog must expose its pending state");
    assert.equal(await pendingUnlock.isDisabled(), true, "the unlock confirmation must be disabled while pending");
    assert.equal(await cancelUnlock.isDisabled(), true, "Cancel must be disabled while split unlocking is pending");
    assert.equal(
      writes.filter(write => write.payload.action === "unlock_split_products").length,
      unlockWriteCount + 1,
      "repeated administrator unlock confirmation must issue exactly one request",
    );

    unlockGate.release();
    const unlockResponse = await unlockResponsePromise;
    assert.equal(unlockResponse.ok(), true, "administrator split unlocking must succeed");
  } finally {
    unlockGate.release();
    await unlockResponsePromise.catch(() => undefined);
    if (splitWorkflowGate === unlockGate) splitWorkflowGate = null;
  }
  await unlockDialog.waitFor({ state: "detached" });

  const unlockWrites = writes.filter(write => write.payload.action === "unlock_split_products");
  const unlockWrite = unlockWrites[unlockWrites.length - 1];
  assert.equal(unlockWrites.length, unlockWriteCount + 1, "administrator unlocking must persist exactly once");
  assert.equal(unlockWrite.payload.updatedAt, preUnlockUpdatedAt, "unlocking must carry the latest locked-order revision");
  assert.equal(unlockWrite.splitLockedAtRequest, true, "the split must be locked when the unlock request begins");
  assert.equal(persistedContract.splitLocked, false, "administrator unlocking must clear the split lock");
  assert.equal(persistedContract.splitLockedAt, "");
  assert.equal(persistedContract.splitLockedBy, "");
  assert.equal(persistedContract.splitLockedByName, "");
  assert.equal(persistedContract.contractLocked, false, "unlocking split results must leave the independently unlocked order unchanged");
  assert.equal(
    persistedContract.splitProductLines.some(line => line.isContractFallback === true),
    false,
    "split unlocking must remove the fallback marker from a deleted-source snapshot",
  );
  const dematerializedOrphan = persistedContract.splitProductLines.find(
    line => line.sourceContractLineId === contractProductB.id,
  );
  assert.ok(dematerializedOrphan, "split unlocking must retain a materialized snapshot whose source was deleted while locked");
  assert.equal(dematerializedOrphan.sourceGroup, "other", "the retained deleted-source snapshot must belong to the non-contract group");
  assert.equal(
    Object.hasOwn(dematerializedOrphan, "isContractFallback"),
    false,
    "the retained deleted-source snapshot must become an ordinary editable row",
  );
  assert.deepEqual(
    persistedContract.contractDetails.splitProductLines,
    persistedContract.splitProductLines,
    "dematerialized split rows must stay synchronized in contract details",
  );

  await selectWorkflowStage(drawer, "拆单");
  const unlockedContractTable = await openContractProductTable(drawer);
  await unlockedContractTable.getByText("暂无合同产品", { exact: true }).waitFor();
  assert.equal(await unlockedContractTable.getByRole("button", { name: /^拆单/ }).count(), 0, "a deleted source must not regain a split action after unlocking");
  const unlockedResultTable = await openSplitResultTable(drawer);
  assert.equal(await unlockedResultTable.getByRole("spinbutton").count(), 3, "administrator unlocking must restore every retained quantity editor");
  assert.equal(await unlockedResultTable.getByRole("textbox").count(), 3, "administrator unlocking must restore every retained remark editor");
  assert.equal(
    await unlockedResultTable.getByRole("button", { name: /^删除拆单产品/ }).count(),
    3,
    "administrator unlocking must restore split-row deletion",
  );
  await drawer.locator("[data-sales-order-detail-footer]").getByRole("button", { name: "锁定拆单结果", exact: true }).waitFor();
  const nonContractSourceCell = unlockedResultTable.locator('tbody th[scope="rowgroup"]').filter({ hasText: "非合同新增产品" });
  await nonContractSourceCell.waitFor();
  assert.equal(await nonContractSourceCell.evaluate(element => element.rowSpan), 3, "the orphaned fallback must join the shared non-contract group");
  const orphanedFallbackRow = unlockedResultTable.locator("tbody tr").filter({ hasText: contractProductB.productName });
  assert.equal(await orphanedFallbackRow.count(), 1, "the orphaned fallback must remain visible after its source is deleted");
  assert.equal(await orphanedFallbackRow.getByText("未拆单", { exact: true }).count(), 0, "an orphaned fallback must no longer use the contract fallback treatment");
  assert.equal(await orphanedFallbackRow.getByRole("spinbutton").count(), 1, "an orphaned fallback must become directly editable");
  assert.equal(await orphanedFallbackRow.getByRole("button", { name: /^删除拆单产品/ }).count(), 1, "an orphaned fallback must expose normal non-contract deletion");

  drawer = await assertSplitDeleteAutoSave(page, drawer, unlockedResultTable);

  persistedContract = { ...persistedContract, canUnlockSplit: false };
  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  drawer = await openContractDrawer(page);
  await selectWorkflowStage(drawer, "拆单");
  const limitedFooter = drawer.locator("[data-sales-order-detail-footer]");
  const limitedLockTrigger = limitedFooter.getByRole("button", { name: "锁定拆单结果", exact: true });
  await limitedLockTrigger.click();
  const limitedLockDialog = page.getByRole("alertdialog", { name: "确认锁定拆单结果", exact: true });
  await limitedLockDialog.waitFor();
  const limitedLockResponsePromise = page.waitForResponse(isSplitLockResponse);
  await limitedLockDialog.getByRole("button", { name: "确认锁定", exact: true }).click();
  assert.equal((await limitedLockResponsePromise).ok(), true, "a user with edit access must be able to lock the completed split");
  await limitedLockDialog.waitFor({ state: "detached" });
  const lockedStatus = limitedFooter.locator("[data-split-lock-status]");
  await lockedStatus.waitFor();
  await page.waitForFunction(() => document.activeElement?.hasAttribute("data-split-lock-status"));
  assert.equal(
    await lockedStatus.evaluate(element => element === document.activeElement),
    true,
    "locking without unlock permission must restore focus to the persistent locked status",
  );
  assert.equal(
    await limitedFooter.getByRole("button", { name: "解除拆单锁定", exact: true }).count(),
    0,
    "a user without unlock permission must not receive the administrator unlock action",
  );

  return {
    drawer,
    geometry: {
      footerWidth: footerBox.width,
      buttonWidth: lockButtonBox.width,
      buttonHeight: lockButtonBox.height,
      centerOffset: (lockButtonBox.x + lockButtonBox.width / 2) - (footerBox.x + footerBox.width / 2),
    },
  };
}

async function assertSplitDeleteAutoSave(page, drawer, resultTable) {
  const targetName = splitCatalogProduct.label;
  const targetLine = persistedContract.splitProductLines.find(line => line.productName === targetName);
  assert.ok(targetLine, "the delete regression needs one persisted split row to remove");
  resultTable = await openSplitResultTable(drawer);

  const footer = drawer.locator("[data-sales-order-detail-footer]");
  const targetRow = () => resultTable.getByRole("row").filter({ hasText: targetName });
  const deleteTrigger = () => targetRow().getByRole("button", {
    name: `删除拆单产品${targetName}`,
    exact: true,
  });
  const deleteDialog = () => page.getByRole("alertdialog", {
    name: "确认删除拆单产品",
    exact: true,
  });
  const splitSaveCount = () => writes.filter(write => write.payload.action === "save_split_products").length;

  await deleteTrigger().waitFor();
  assert.equal(
    await deleteTrigger().getAttribute("data-ai-action"),
    "sales-order.split-product.delete.open",
    "the delete trigger must expose a stable domain action locator",
  );
  assert.equal(await footer.getByRole("button", { name: "保存", exact: true }).count(), 0, "saved split results must not show a second Save action");
  assert.equal(await footer.getByRole("button", { name: "取消", exact: true }).count(), 0, "saved split results must not show a pending Cancel action");

  const rowsBeforeCancel = clone(persistedContract.splitProductLines);
  const writesBeforeCancel = splitSaveCount();
  await deleteTrigger().click();
  let dialog = deleteDialog();
  await dialog.waitFor();
  await assertSplitWorkspaceSelection(drawer, "拆单结果");
  await dialog.getByText(targetName, { exact: true }).waitFor();
  await page.screenshot({ path: splitDeleteScreenshotPath, fullPage: false });
  assert.equal(
    await dialog.getByRole("button", { name: "确认删除", exact: true }).getAttribute("data-ai-action"),
    "sales-order.split-product.delete.confirm",
    "the destructive confirmation must expose a stable domain action locator",
  );
  assert.deepEqual(persistedContract.splitProductLines, rowsBeforeCancel, "opening delete confirmation must not mutate persisted split rows");
  assert.equal(splitSaveCount(), writesBeforeCancel, "opening delete confirmation must not save");
  const cancelDelete = dialog.getByRole("button", { name: "取消", exact: true });
  await page.waitForFunction(() => document.activeElement?.hasAttribute("data-split-delete-confirm-initial"));
  assert.equal(await cancelDelete.evaluate(element => element === document.activeElement), true, "delete confirmation must initially focus Cancel");
  await dialog.press("Escape");
  await dialog.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-action") === "sales-order.split-product.delete.open");
  assert.equal(await deleteTrigger().evaluate(element => element === document.activeElement), true, "closing delete confirmation with Escape must restore focus to its trigger");
  await assertSplitWorkspaceSelection(drawer, "拆单结果");
  assert.deepEqual(persistedContract.splitProductLines, rowsBeforeCancel, "closing deletion with Escape must retain the split row");
  assert.equal(splitSaveCount(), writesBeforeCancel, "closing deletion with Escape must not issue save_split_products");

  await deleteTrigger().click();
  dialog = deleteDialog();
  await dialog.waitFor();
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  await dialog.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-action") === "sales-order.split-product.delete.open");
  assert.equal(await deleteTrigger().evaluate(element => element === document.activeElement), true, "cancelling deletion must restore focus to its result-row trigger");
  await assertSplitWorkspaceSelection(drawer, "拆单结果");
  await targetRow().waitFor();
  assert.deepEqual(persistedContract.splitProductLines, rowsBeforeCancel, "cancelling deletion must retain the split row");
  assert.equal(splitSaveCount(), writesBeforeCancel, "cancelling deletion must not issue save_split_products");
  assert.equal(await footer.getByRole("button", { name: "保存", exact: true }).count(), 0, "cancelling deletion must not create a pending Save state");

  const failureMessage = "模拟拆单产品删除保存失败";
  splitSaveFailure = failureMessage;
  expectedSplitSaveFailureResponses += 1;
  expectedSplitSaveFailureConsoleErrors += 1;
  await deleteTrigger().click();
  dialog = deleteDialog();
  await dialog.waitFor();
  const failedResponsePromise = page.waitForResponse(isSplitSaveResponse);
  await dialog.getByRole("button", { name: "确认删除", exact: true }).click();
  const failedResponse = await failedResponsePromise;
  assert.equal(failedResponse.status(), 500, "the regression mock must reject the first confirmed deletion");
  await drawer.getByText(failureMessage, { exact: true }).waitFor();
  assert.equal(expectedSplitSaveFailureResponses, 0, "the expected failed save response must be observed exactly once");
  assert.deepEqual(persistedContract.splitProductLines, rowsBeforeCancel, "a failed delete save must retain the persisted split row");
  await targetRow().waitFor();
  assert.equal(splitSaveCount(), writesBeforeCancel + 1, "a failed confirmation must still issue exactly one save attempt");
  assert.equal(await footer.getByRole("button", { name: "保存", exact: true }).count(), 0, "a failed automatic delete must not fall back to a second Save action");
  if (await dialog.isVisible().catch(() => false)) {
    await dialog.getByRole("button", { name: "取消", exact: true }).click();
    await dialog.waitFor({ state: "detached" });
  }
  await assertSplitWorkspaceSelection(drawer, "拆单结果");

  await deleteTrigger().click();
  dialog = deleteDialog();
  await dialog.waitFor();
  const saveCountBeforeSuccess = splitSaveCount();
  const rowsBeforeSuccess = clone(persistedContract.splitProductLines);
  const preDeleteUpdatedAt = persistedContract.updatedAt;
  const saveGate = createRequestGate();
  splitSaveGate = saveGate;
  const deleteResponsePromise = page.waitForResponse(isSplitSaveResponse);
  try {
    const confirmDelete = dialog.getByRole("button", { name: "确认删除", exact: true });
    await confirmDelete.evaluate((element) => {
      element.click();
      element.click();
    });
    await saveGate.started;
    const pendingDelete = dialog.getByRole("button", { name: "删除中...", exact: true });
    await pendingDelete.waitFor();
    assert.equal(await dialog.getAttribute("aria-busy"), "true", "the delete alertdialog must expose its pending state");
    assert.equal(await pendingDelete.isDisabled(), true, "the delete confirmation must be disabled while saving");
    assert.equal(await dialog.getByRole("button", { name: "取消", exact: true }).isDisabled(), true, "Cancel must be disabled while deletion is saving");
    assert.equal(splitSaveCount(), saveCountBeforeSuccess + 1, "rapid repeated delete confirmation must issue exactly one save request");
    await dialog.press("Escape");
    assert.equal(await dialog.isVisible(), true, "Escape must not dismiss deletion while its save is pending");
    await assertSplitWorkspaceSelection(drawer, "拆单结果");

    saveGate.release();
    const deleteResponse = await deleteResponsePromise;
    assert.equal(deleteResponse.ok(), true, "confirmed deletion must save successfully");
  } finally {
    saveGate.release();
    await deleteResponsePromise.catch(() => undefined);
    if (splitSaveGate === saveGate) splitSaveGate = null;
  }
  await dialog.waitFor({ state: "detached" });
  await assertSplitWorkspaceSelection(drawer, "拆单结果");

  const successfulWrite = writes.filter(write => write.payload.action === "save_split_products").at(-1);
  assert.ok(successfulWrite, "confirmed deletion must issue save_split_products");
  assert.equal(splitSaveCount(), saveCountBeforeSuccess + 1, "confirmed deletion must persist exactly once");
  assert.equal(successfulWrite.payload.updatedAt, preDeleteUpdatedAt, "automatic deletion must carry the latest revision");
  assert.equal(successfulWrite.payload.splitProductLines.length, rowsBeforeSuccess.length - 1, "automatic deletion must save the remaining rows only");
  assert.equal(
    successfulWrite.payload.splitProductLines.some(line => line.id === targetLine.id),
    false,
    "the automatic save payload must omit the confirmed split row",
  );
  assert.equal(persistedContract.splitProductLines.length, rowsBeforeSuccess.length - 1, "successful deletion must persist immediately");
  assert.equal(persistedContract.splitProductLines.some(line => line.id === targetLine.id), false, "the confirmed split row must stay deleted");
  await targetRow().waitFor({ state: "detached" });
  assert.equal(await footer.getByRole("button", { name: "保存", exact: true }).count(), 0, "successful automatic deletion must not leave a second Save action");
  assert.equal(await footer.getByRole("button", { name: "取消", exact: true }).count(), 0, "successful automatic deletion must not leave a pending Cancel action");
  assert.equal(await footer.getByRole("button", { name: "锁定拆单结果", exact: true }).isEnabled(), true, "successful automatic deletion must return directly to the saved split state");

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  const reopenedDrawer = await openContractDrawer(page);
  await selectWorkflowStage(reopenedDrawer, "拆单");
  await assertSplitWorkspaceSelection(reopenedDrawer, "合同产品");
  const reopenedTable = await openSplitResultTable(reopenedDrawer);
  assert.equal(await reopenedTable.getByText(targetName, { exact: true }).count(), 0, "the deleted split row must remain absent after reopening the order");
  assert.equal(await reopenedTable.locator("tbody tr").count(), rowsBeforeSuccess.length - 1, "reopening must load only the persisted remaining split rows");
  const reopenedFooter = reopenedDrawer.locator("[data-sales-order-detail-footer]");
  assert.equal(await reopenedFooter.getByRole("button", { name: "保存", exact: true }).count(), 0, "reopening after automatic deletion must not reveal a Save action");
  assert.equal(await reopenedFooter.getByRole("button", { name: "取消", exact: true }).count(), 0, "reopening after automatic deletion must not reveal a pending Cancel action");
  return reopenedDrawer;
}

async function assertTenKindSplitButton(drawer) {
  await selectWorkflowStage(drawer, "拆单");
  const contractProductTable = await openContractProductTable(drawer);
  const sourceRow = contractProductTable.getByRole("row").filter({ hasText: contractProductA.productName });
  const operationCell = sourceRow.locator("td.split-operation-cell");
  const splitButton = sourceRow.getByRole("button", {
    name: `拆单（10）：${contractProductA.productName}`,
    exact: true,
  });

  await splitButton.waitFor();
  assert.equal(await splitButton.count(), 1, "product A must expose one accessible two-digit split action");
  assert.equal(await splitButton.isVisible(), true, "the two-digit split action must be visible");
  assert.equal(
    (await splitButton.textContent()).trim(),
    "拆单（10）",
    "the two-digit split count must be visible in the button text",
  );
  assert.equal(
    await splitButton.getAttribute("aria-label"),
    `拆单（10）：${contractProductA.productName}`,
    "the two-digit split action must expose the complete visible label and contract product name",
  );
  assert.equal(
    await splitButton.evaluate(element => (
      element.classList.contains("border-amber-300")
      && element.classList.contains("bg-amber-50")
      && element.classList.contains("text-amber-700")
    )),
    true,
    "the two-digit split action must retain the orange completed state",
  );

  const [operationCellBox, splitButtonBox] = await Promise.all([
    operationCell.boundingBox(),
    splitButton.boundingBox(),
  ]);
  assert.ok(operationCellBox, "the two-digit split operation cell must have measurable geometry");
  assert.ok(splitButtonBox, "the two-digit split button must have measurable geometry");
  assert.ok(
    operationCellBox.width >= expectedSplitOperationWidth - splitOperationWidthTolerance
      && operationCellBox.width <= expectedSplitOperationWidth + splitOperationWidthTolerance,
    `the two-digit split operation cell must be ${expectedSplitOperationWidth}px (tolerance ${splitOperationWidthTolerance}px); received ${operationCellBox.width}px`,
  );
  assert.ok(
    splitButtonBox.x >= operationCellBox.x - 0.5
      && splitButtonBox.x + splitButtonBox.width <= operationCellBox.x + operationCellBox.width + 0.5,
    `the complete two-digit split button must stay inside its operation cell; cell=${JSON.stringify(operationCellBox)}, button=${JSON.stringify(splitButtonBox)}`,
  );
  const buttonTextGeometry = await splitButton.evaluate(element => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth,
  }));
  assert.ok(
    buttonTextGeometry.scrollWidth <= buttonTextGeometry.clientWidth + 1,
    `the visible split count must not be clipped; geometry=${JSON.stringify(buttonTextGeometry)}`,
  );

  const untouchedSourceRow = contractProductTable.getByRole("row").filter({ hasText: contractProductB.productName });
  const isolatedSourceButton = untouchedSourceRow.getByRole("button", {
    name: `拆单（1）：${contractProductB.productName}`,
    exact: true,
  });
  await isolatedSourceButton.waitFor();
  assert.equal(
    (await isolatedSourceButton.textContent()).trim(),
    "拆单（1）",
    "two legacy rows with the same five-field identity must count as one kind on their own sourceContractLineId",
  );
  assert.equal(
    await drawer.getByRole("tablist", { name: "拆单产品分类", exact: true }).count(),
    0,
    "the two-digit split state must not restore the removed category rail",
  );
  const resultTable = await openSplitResultTable(drawer);
  const sourceCells = resultTable.locator('tbody th[scope="rowgroup"]');
  const productASource = sourceCells.filter({ hasText: contractProductA.productName });
  const productBSource = sourceCells.filter({ hasText: contractProductB.productName });
  const orphanSource = sourceCells.filter({ hasText: "非合同新增产品" });
  assert.equal(
    await productASource.evaluate(element => element.rowSpan),
    12,
    "product A must contain twelve rows while productId and legacy identity deduplication yields ten visible kinds",
  );
  assert.equal(
    await productBSource.evaluate(element => element.rowSpan),
    2,
    "product B must retain both no-productId legacy rows so their combination-key deduplication is exercised",
  );
  assert.equal(
    await orphanSource.count(),
    1,
    "all orphan rows must render under one non-contract source cell",
  );
  assert.equal(
    await orphanSource.evaluate(element => element.rowSpan),
    2,
    "orphan rows from different deleted sources must merge into the non-contract group",
  );
  assert.equal(
    await resultTable.locator("tbody tr").count(),
    16,
    "the combined result table must contain product A, product B, and orphan rows",
  );
  assert.equal(await resultTable.getByText("已删除合同产品", { exact: true }).count(), 0);
  assert.equal(await resultTable.getByText("另一个已删除合同产品", { exact: true }).count(), 0);
  await drawer.getByText("共 16 项", { exact: true }).waitFor();
}

async function assertSplitResultLayout(page, drawer, contractProductTable, sourceRow, resultTable, resultRow, longCodeRow) {
  const upperHeader = contractProductTable.locator("thead th.split-operation-cell");
  const upperCell = sourceRow.locator("td.split-operation-cell");
  const splitButton = upperCell.getByRole("button", { name: /^拆单/ });
  const lowerHeader = resultTable.locator("thead th.split-result-operation-cell");
  const lowerCell = resultRow.locator("td.split-result-operation-cell");
  const resultScroller = resultTable.locator("xpath=..");
  const resultWorkspace = resultScroller.locator("xpath=..");
  const quantityInput = resultTable.getByLabel(`${splitCatalogProduct.label}实际数量`, { exact: true });
  const remarkInput = resultTable.getByLabel(`${splitCatalogProduct.label}备注`, { exact: true });
  const longCode = longCodeRow.locator("td.split-result-kingdee-cell > div");

  await selectSplitWorkspaceTab(drawer, "合同产品");
  const [upperHeaderBox, upperCellBox, splitButtonBox] = await Promise.all([
    upperHeader.boundingBox(),
    upperCell.boundingBox(),
    splitButton.boundingBox(),
  ]);
  const splitButtonStyle = await splitButton.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      boxSizing: style.boxSizing,
      fontSize: style.fontSize,
      minWidth: style.minWidth,
      paddingInline: `${style.paddingLeft} ${style.paddingRight}`,
      whiteSpace: style.whiteSpace,
    };
  });

  await selectSplitWorkspaceTab(drawer, "拆单结果");
  const [lowerHeaderBox, lowerCellBox, quantityBox, remarkBox] = await Promise.all([
    lowerHeader.boundingBox(),
    lowerCell.boundingBox(),
    quantityInput.boundingBox(),
    remarkInput.boundingBox(),
  ]);
  for (const [name, box] of Object.entries({ upperHeaderBox, upperCellBox, splitButtonBox, lowerHeaderBox, lowerCellBox, quantityBox, remarkBox })) {
    assert.ok(box, `${name} must have measurable desktop geometry`);
  }

  for (const [name, box] of Object.entries({ upperHeaderBox, upperCellBox })) {
    assert.ok(
      box.width >= expectedSplitOperationWidth - splitOperationWidthTolerance
        && box.width <= expectedSplitOperationWidth + splitOperationWidthTolerance,
      `${name} must use the shared ${expectedSplitOperationWidth}px operation-column width (tolerance ${splitOperationWidthTolerance}px); received ${box.width}px`,
    );
  }
  for (const [name, box] of Object.entries({ lowerHeaderBox, lowerCellBox })) {
    assert.ok(
      box.width >= 63 && box.width <= 65,
      `${name} must keep the split-result 64px operation-column width; received ${box.width}px`,
    );
  }
  assert.ok(
    splitButtonBox.x >= upperCellBox.x - 0.5
      && splitButtonBox.x + splitButtonBox.width <= upperCellBox.x + upperCellBox.width + 0.5,
    `the split button must remain fully inside the compact operation cell; cell=${JSON.stringify(upperCellBox)}, button=${JSON.stringify(splitButtonBox)}, style=${JSON.stringify(splitButtonStyle)}`,
  );
  assert.equal(await resultTable.getByRole("columnheader", { name: "合同产品", exact: true }).count(), 1);
  assert.equal(await resultTable.getByRole("columnheader", { name: "来源合同产品", exact: true }).count(), 0);
  assert.equal(await resultRow.count(), 1, "the first split product must render as one result row");
  assert.equal(await longCodeRow.count(), 1, "the second split product must render as one result row");
  const sourceCell = resultTable.locator('tbody th[scope="rowgroup"]').filter({ hasText: contractProductA.productName });
  assert.equal(await sourceCell.count(), 1, "one contract product must render one merged source cell");
  assert.equal(await sourceCell.evaluate(element => element.rowSpan), 2, "the merged source cell must span both split rows");

  const headerWidths = await resultTable.locator("thead tr").evaluate((row) => Object.fromEntries(
    Array.from(row.cells).map(cell => [cell.textContent.trim(), cell.getBoundingClientRect().width]),
  ));
  assert.ok(Math.abs(headerWidths["金蝶代码"] - 144) <= 1, `Kingdee column must be 144px; received ${headerWidths["金蝶代码"]}px`);
  assert.ok(Math.abs(headerWidths["实际数量"] - 136) <= 1, `actual quantity column must be 136px; received ${headerWidths["实际数量"]}px`);
  assert.ok(Math.abs(headerWidths["备注"] - 256) <= 1, `remark column must be 256px; received ${headerWidths["备注"]}px`);
  assert.ok(quantityBox.width >= 108, `actual quantity input must be comfortably editable; received ${quantityBox.width}px`);
  assert.ok(remarkBox.width >= 228, `remark input must use the widened column; received ${remarkBox.width}px`);

  const quantityAppearance = await quantityInput.evaluate(element => getComputedStyle(element).appearance);
  assert.ok(["textfield", "none"].includes(quantityAppearance), `number spinner must be hidden; received appearance=${quantityAppearance}`);
  const codeLayout = await longCode.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      webkitLineClamp: style.webkitLineClamp,
      wordBreak: style.wordBreak,
      lineHeight: Number.parseFloat(style.lineHeight),
      height: element.getBoundingClientRect().height,
    };
  });
  assert.equal(codeLayout.webkitLineClamp, "3", "Kingdee code must be clamped to three lines");
  assert.equal(codeLayout.wordBreak, "break-all", "Kingdee code must wrap inside its fixed column");
  assert.ok(codeLayout.height <= codeLayout.lineHeight * 3 + 1, "Kingdee code must not exceed three lines");
  assert.ok(codeLayout.height >= codeLayout.lineHeight * 2.5, "the long Kingdee fixture must visibly exercise three-line wrapping");

  const scrollGeometry = await resultScroller.evaluate((element) => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth,
    overflowX: getComputedStyle(element).overflowX,
    scrollbarCssHeight: getComputedStyle(element, "::-webkit-scrollbar").height,
  }));
  const [workspaceBox, scrollerBox] = await Promise.all([
    resultWorkspace.boundingBox(),
    resultScroller.boundingBox(),
  ]);
  assert.ok(workspaceBox, "the split result workspace must have measurable geometry");
  assert.ok(scrollerBox, "the split result scroller must have measurable geometry");
  assert.ok(
    scrollerBox.width >= workspaceBox.width - 2.5,
    `the combined result table must fill the space released by the removed category rail; workspace=${workspaceBox.width}px, scroller=${scrollerBox.width}px`,
  );
  assert.ok(
    Math.abs(scrollerBox.x - workspaceBox.x) <= 1.5,
    `the result scroller must start at the workspace's left edge; workspace=${JSON.stringify(workspaceBox)}, scroller=${JSON.stringify(scrollerBox)}`,
  );
  assert.equal(scrollGeometry.overflowX, "scroll", "the split result must expose a persistent horizontal scrollbar");
  assert.ok(
    scrollGeometry.scrollWidth - scrollGeometry.clientWidth >= 160,
    `the result table must retain usable horizontal overflow; received ${scrollGeometry.scrollWidth - scrollGeometry.clientWidth}px`,
  );
  assert.ok(
    Number.parseFloat(scrollGeometry.scrollbarCssHeight) >= 8,
    `the horizontal drag bar must keep its visible CSS height; received ${scrollGeometry.scrollbarCssHeight}`,
  );
  const stickyRightBefore = lowerCellBox.x + lowerCellBox.width;
  const scrollLeft = await resultScroller.evaluate((element) => {
    element.scrollLeft = element.scrollWidth;
    return element.scrollLeft;
  });
  assert.ok(scrollLeft >= 160, `the result scrollbar must be draggable; received scrollLeft=${scrollLeft}`);
  const lowerCellAfterScroll = await lowerCell.boundingBox();
  assert.ok(lowerCellAfterScroll, "sticky operation cell must remain measurable after horizontal scrolling");
  assert.ok(
    Math.abs((lowerCellAfterScroll.x + lowerCellAfterScroll.width) - stickyRightBefore) <= 1,
    "the operation column must remain fixed while the result table scrolls",
  );
  await resultScroller.evaluate(element => { element.scrollLeft = 0; });
  assert.ok(
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    "wide split results must not cause page-level horizontal overflow",
  );
  return {
    upperHeaderWidth: upperHeaderBox.width,
    upperCellWidth: upperCellBox.width,
    lowerHeaderWidth: lowerHeaderBox.width,
    lowerCellWidth: lowerCellBox.width,
    splitButtonWidth: splitButtonBox.width,
    kingdeeColumnWidth: headerWidths["金蝶代码"],
    actualQuantityColumnWidth: headerWidths["实际数量"],
    remarkColumnWidth: headerWidths["备注"],
    resultTableWidth: scrollGeometry.scrollWidth,
    resultViewportWidth: scrollGeometry.clientWidth,
    resultWorkspaceWidth: workspaceBox.width,
    scrollbarCssHeight: scrollGeometry.scrollbarCssHeight,
    sourceRowspan: 2,
  };
}

function isSplitSaveResponse(response) {
  if (!isContractPutResponse(response)) return false;
  try {
    return response.request().postDataJSON()?.action === "save_split_products";
  } catch {
    return false;
  }
}

function isSplitLockResponse(response) {
  if (!isContractPutResponse(response)) return false;
  try {
    return response.request().postDataJSON()?.action === "lock_split_products";
  } catch {
    return false;
  }
}

function isSplitUnlockResponse(response) {
  if (!isContractPutResponse(response)) return false;
  try {
    return response.request().postDataJSON()?.action === "unlock_split_products";
  } catch {
    return false;
  }
}

function isOrderLockResponse(response) {
  if (!isContractPutResponse(response)) return false;
  try {
    return response.request().postDataJSON()?.action === "lock_contract";
  } catch {
    return false;
  }
}

function isOrderUnlockResponse(response) {
  if (!isContractPutResponse(response)) return false;
  try {
    return response.request().postDataJSON()?.action === "unlock_contract";
  } catch {
    return false;
  }
}

function isContractPutResponse(response) {
  const request = response.request();
  const url = new URL(response.url());
  return request.method() === "PUT"
    && url.pathname.endsWith(`/crm-parity/contracts/${persistedContract.id}`);
}

function createRequestGate() {
  let release;
  let markStarted;
  const wait = new Promise(resolve => { release = resolve; });
  const started = new Promise(resolve => { markStarted = resolve; });
  return { wait, started, markStarted, release };
}

function nextRevision() {
  revision += 1;
  return revisionText();
}

function revisionText() {
  return `2099-01-01T09:00:${String(revision).padStart(2, "0")}+08:00`;
}

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
