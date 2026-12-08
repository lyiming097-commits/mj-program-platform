import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const viewport = { width: 1440, height: 900 };
const screenshotPrefix = process.env.ORDER_DETAIL_SHIPMENT_SCREENSHOT_PREFIX
  || `/tmp/production-order-detail-shipment-${process.pid}`;

const customer = {
  id: "CUSTOMER-ORDER-SHIPMENT",
  customerId: "CUSTOMER-ORDER-SHIPMENT",
  name: "订单发货验收客户",
  shortName: "发货验收客户",
  fullName: "订单发货验收客户有限公司",
  owner: "发货验收销售",
  canEdit: true,
};

const splitProducts = [
  {
    id: "SPLIT-SHIPMENT-A",
    sourceContractLineId: "CONTRACT-LINE-A",
    sourceGroup: "contract",
    productId: "PRODUCT-SPLIT-A",
    kingdeeCode: "KD-SPLIT-A",
    productName: "拆单触控主机",
    specModel: "TOUCH-A",
    brandModel: "迈杰",
    unit: "台",
    perUnitQuantity: 1,
    quantity: 5,
  },
  {
    id: "SPLIT-SHIPMENT-B",
    sourceContractLineId: "CONTRACT-LINE-A",
    sourceGroup: "contract",
    productId: "PRODUCT-SPLIT-B",
    kingdeeCode: "KD-SPLIT-B",
    productName: "拆单触控主机",
    specModel: "STAND-B",
    brandModel: "迈杰",
    unit: "套",
    perUnitQuantity: 1,
    quantity: 3,
  },
  {
    id: "SPLIT-SHIPMENT-C",
    sourceContractLineId: "",
    sourceGroup: "other",
    productId: "PRODUCT-SPLIT-C",
    kingdeeCode: "KD-SPLIT-C",
    productName: "非合同包装组件",
    specModel: "PACKAGE-C",
    brandModel: "迈杰",
    unit: "套",
    perUnitQuantity: 1,
    quantity: 2,
  },
];

const unlockedOrder = makeOrder({
  id: "ORDER-SHIPMENT-UNLOCKED",
  name: "未锁单发货验收订单",
  contractNo: "SO-SHIP-UNLOCKED",
  contractLocked: false,
});
const lockedOrder = makeOrder({
  id: "ORDER-SHIPMENT-LOCKED",
  name: "已锁单发货验收订单",
  contractNo: "SO-SHIP-LOCKED",
  contractLocked: true,
});

const shipments = [makeExistingShipment()];
const apiTrace = {
  shipmentReads: [],
  shipmentContractReads: [],
  creates: [],
};
const createGate = responseGate();
let shipmentSourceMode = "normal";
let expectShipmentSourceFailure = false;

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const page = await browser.newPage({ viewport });
  const problems = [];

  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await installSalesMocks(page);

  page.on("console", (message) => {
    const expectedSourceFailure = expectShipmentSourceFailure
      && message.text().includes("status of 503");
    if (["warning", "error"].includes(message.type()) && !expectedSourceFailure) {
      problems.push(`console: ${message.text()}`);
    }
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));
  page.on("response", (response) => {
    const expectedSourceFailure = expectShipmentSourceFailure
      && response.status() === 503
      && response.url().includes("/crm-parity/shipment-contracts");
    if (response.status() >= 400 && !expectedSourceFailure) {
      problems.push(`response: ${response.status()} ${response.url()}`);
    }
  });

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const orderPage = page.locator('[data-crm-parity-page="orders"]');
  await orderPage.getByRole("heading", { name: "订单列表", exact: true }).waitFor();

  await openOrder(orderPage, unlockedOrder);
  let orderDrawer = page.getByRole("dialog", { name: unlockedOrder.name, exact: true });
  await openShippingStage(orderDrawer);
  await assertShipmentProgress(orderDrawer, {
    status: "未开始",
    percentage: 0,
    shippedQuantity: 0,
    totalQuantity: 10,
  });

  const unlockedCreate = orderDrawer.locator('[data-ai-action="orders.ledger.shipping.create"]');
  await unlockedCreate.waitFor();
  await unlockedCreate.evaluate(async (element) => {
    for (let attempt = 0; attempt < 60 && element.disabled; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.equal(await unlockedCreate.evaluate((element) => element.tagName), "BUTTON");
  assert.equal(await unlockedCreate.getAttribute("type"), "button");
  assert.equal((await unlockedCreate.innerText()).trim(), "新增发货");
  assert.equal(await unlockedCreate.isEnabled(), true, "an unlocked order with remaining split products must allow shipment creation");
  assert.equal(await unlockedCreate.getAttribute("aria-describedby"), null, "an available create action must not reference a disabled reason");
  await unlockedCreate.click();
  const unlockedShipmentDrawer = page.getByRole("dialog", { name: "新增发货", exact: true });
  await unlockedShipmentDrawer.waitFor();
  await unlockedShipmentDrawer.getByRole("button", { name: "关闭新增发货", exact: true }).click();
  await unlockedShipmentDrawer.waitFor({ state: "detached" });

  const unlockedViews = await assertShippingViewTabs(orderDrawer, "全部");
  let unlockedPanel = await shippingViewPanel(orderDrawer, "全部");
  await assertShipmentProductCodes(unlockedPanel, {
    visible: ["KD-SPLIT-A", "KD-SPLIT-B", "KD-SPLIT-C"],
  });
  await selectShippingView(unlockedViews, "已发");
  unlockedPanel = await shippingViewPanel(orderDrawer, "已发");
  await assertEmptyShipmentProductView(
    unlockedPanel,
    "当前订单暂无已发产品",
    ["KD-SPLIT-A", "KD-SPLIT-B", "KD-SPLIT-C"],
  );
  await selectShippingView(unlockedViews, "发货流水");
  const unlockedLedgerPanel = await shippingViewPanel(orderDrawer, "发货流水");
  await unlockedLedgerPanel.getByRole("status").getByText("当前订单暂无发货流水", { exact: true }).waitFor();
  assert.equal(
    await unlockedLedgerPanel.getByText("TRACK-SPLIT-EXISTING", { exact: true }).count(),
    0,
    "shipment records from another order must not appear in the current order ledger",
  );

  await closeOrder(orderDrawer);
  await openOrder(orderPage, lockedOrder);
  orderDrawer = page.getByRole("dialog", { name: lockedOrder.name, exact: true });
  await openShippingStage(orderDrawer);

  const createButton = orderDrawer.locator('[data-ai-action="orders.ledger.shipping.create"]');
  await createButton.waitFor();
  await createButton.evaluate(async (element) => {
    for (let attempt = 0; attempt < 60 && element.disabled; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.equal(await createButton.evaluate((element) => element.tagName), "BUTTON");
  assert.equal(await createButton.getAttribute("type"), "button");
  assert.equal(await createButton.isEnabled(), true, "a locked order with remaining split products must allow shipment creation");
  await assertShipmentProgress(orderDrawer, {
    status: "进行中",
    percentage: 32.5,
    shippedQuantity: 3.25,
    totalQuantity: 10,
  });
  await assertTopRightAction(orderDrawer, createButton);

  const shippingViews = await assertShippingViewTabs(orderDrawer, "全部");
  let activePanel = await shippingViewPanel(orderDrawer, "全部");
  await orderDrawer.getByRole("heading", { name: "发货产品", exact: true }).waitFor();
  const shipmentProductRegion = orderDrawer.getByRole("region", { name: "发货产品", exact: true });
  await shipmentProductRegion.getByText("共 3 项", { exact: true }).waitFor();
  assert.equal(
    await shipmentProductRegion.getByText("共 1 条", { exact: true }).count(),
    0,
    "the all-products view must show product statistics instead of the shipment-ledger count",
  );
  await assertShipmentProductCodes(activePanel, {
    visible: ["KD-SPLIT-A", "KD-SPLIT-B", "KD-SPLIT-C"],
  });
  const stableLayout = await shippingViewLayout(shippingViews.tablist, activePanel, createButton);
  await orderDrawer.screenshot({ path: `${screenshotPrefix}-all.png` });

  await selectShippingView(shippingViews, "未发");
  activePanel = await shippingViewPanel(orderDrawer, "未发");
  await assertShipmentProductCodes(activePanel, {
    visible: ["KD-SPLIT-A", "KD-SPLIT-B"],
    hidden: ["KD-SPLIT-C"],
  });
  await assertShippingViewLayout(stableLayout, shippingViews.tablist, activePanel, createButton);
  assert.equal(await createButton.isEnabled(), true, "switching to the unshipped view must keep shipment creation available");

  await selectShippingView(shippingViews, "已发");
  activePanel = await shippingViewPanel(orderDrawer, "已发");
  await assertShipmentProductCodes(activePanel, {
    visible: ["KD-SPLIT-C"],
    hidden: ["KD-SPLIT-A", "KD-SPLIT-B"],
  });
  await assertShippingViewLayout(stableLayout, shippingViews.tablist, activePanel, createButton);
  assert.equal(await createButton.isEnabled(), true, "switching to the shipped view must keep shipment creation available");

  await selectShippingView(shippingViews, "发货流水");
  activePanel = await shippingViewPanel(orderDrawer, "发货流水");
  const ledger = activePanel.getByRole("table", { name: "当前订单发货流水", exact: true });
  await ledger.waitFor();
  await ledger.getByText("TRACK-SPLIT-EXISTING", { exact: true }).waitFor();
  await assertShippingViewLayout(stableLayout, shippingViews.tablist, activePanel, createButton);
  assert.equal(await createButton.isEnabled(), true, "switching to the shipment ledger must keep shipment creation available");
  const readsBeforeCreate = apiTrace.shipmentReads.length;
  await orderDrawer.screenshot({ path: `${screenshotPrefix}-entry.png` });

  const refreshButton = orderDrawer.getByRole("button", { name: "刷新发货数据", exact: true });
  shipmentSourceMode = "unmapped";
  await refreshButton.click();
  await assertCreateDisabled(orderDrawer, createButton, "历史发货待对账");
  await assertShipmentProgress(orderDrawer, {
    status: "进行中",
    percentage: 0,
    shippedQuantity: 0,
    totalQuantity: 10,
  });

  shipmentSourceMode = "permission";
  await refreshButton.click();
  await assertCreateDisabled(orderDrawer, createButton, "当前账号无发货权限");

  shipmentSourceMode = "empty";
  await refreshButton.click();
  await assertCreateDisabled(orderDrawer, createButton, "暂无可发货的拆单产品");

  shipmentSourceMode = "fully-shipped";
  await refreshButton.click();
  await assertCreateDisabled(orderDrawer, createButton, "拆单产品已全部发货");
  await assertShipmentProgress(orderDrawer, {
    status: "已完成",
    percentage: 100,
    shippedQuantity: 10,
    totalQuantity: 10,
  });

  shipmentSourceMode = "error";
  expectShipmentSourceFailure = true;
  await refreshButton.click();
  await assertCreateDisabled(orderDrawer, createButton, "拆单产品读取失败，请先刷新");
  expectShipmentSourceFailure = false;

  shipmentSourceMode = "normal";
  await refreshButton.click();
  await createButton.waitFor({ state: "visible" });
  assert.equal(await createButton.isEnabled(), true, "refreshing after a source failure must restore shipment creation");
  await assertShipmentProgress(orderDrawer, {
    status: "进行中",
    percentage: 32.5,
    shippedQuantity: 3.25,
    totalQuantity: 10,
  });

  await createButton.click();
  let shipmentDrawer = page.getByRole("dialog", { name: "新增发货", exact: true });
  await shipmentDrawer.waitFor();
  await assertShipmentInformationFields(shipmentDrawer);
  await shipmentDrawer.getByRole("button", { name: "关闭新增发货", exact: true }).click();
  await shipmentDrawer.waitFor({ state: "detached" });
  await page.waitForFunction(() => (
    document.activeElement?.getAttribute("data-ai-action") === "orders.ledger.shipping.create"
  ));
  assert.equal(
    await createButton.evaluate((element) => document.activeElement === element),
    true,
    "closing an untouched shipment drawer must return focus to the order-level create action",
  );

  await createButton.click();
  shipmentDrawer = page.getByRole("dialog", { name: "新增发货", exact: true });
  await shipmentDrawer.waitFor();
  const shipmentClose = shipmentDrawer.getByRole("button", { name: "关闭新增发货", exact: true });
  await shipmentDrawer.getByLabel("物流公司", { exact: true }).fill("待确认物流");
  await shipmentDrawer.getByLabel("实际运费", { exact: true }).fill("12.50");
  await shipmentDrawer.getByLabel("登记人", { exact: true }).fill("待确认登记人");
  await shipmentClose.click();
  let discardDialog = page.getByRole("dialog", { name: "是否放弃本次发货", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "继续填写", exact: true }).click();
  await discardDialog.waitFor({ state: "detached" });
  assert.equal(
    await shipmentDrawer.getByLabel("物流公司", { exact: true }).inputValue(),
    "待确认物流",
    "continuing after the discard prompt must preserve the shipment draft",
  );
  assert.equal(Number(await shipmentDrawer.getByLabel("实际运费", { exact: true }).inputValue()), 12.5);
  assert.equal(await shipmentDrawer.getByLabel("登记人", { exact: true }).inputValue(), "待确认登记人");
  assert.equal(
    await shipmentClose.evaluate((element) => document.activeElement === element),
    true,
    "canceling the discard prompt must return focus to the shipment close action",
  );
  await shipmentClose.click();
  discardDialog = page.getByRole("dialog", { name: "是否放弃本次发货", exact: true });
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await shipmentDrawer.waitFor({ state: "detached" });
  await page.waitForFunction(() => (
    document.activeElement?.getAttribute("data-ai-action") === "orders.ledger.shipping.create"
  ));

  await createButton.click();
  shipmentDrawer = page.getByRole("dialog", { name: "新增发货", exact: true });
  await shipmentDrawer.waitFor();
  const productTable = shipmentDrawer.getByRole("table", { name: "拆单产品发货数量", exact: true });
  await productTable.waitFor();

  const submit = shipmentDrawer.locator('[data-ai-action="orders.shipment.create.submit"]');
  assert.equal(await submit.isDisabled(), true, "the shipment action must remain disabled until a product is selected");
  assert.equal(await submit.getAttribute("aria-describedby"), "order-shipment-selection-hint");

  const firstCheckbox = shipmentDrawer.getByRole("checkbox", { name: "选择拆单触控主机（KD-SPLIT-A）发货", exact: true });
  const secondCheckbox = shipmentDrawer.getByRole("checkbox", { name: "选择拆单触控主机（KD-SPLIT-B）发货", exact: true });
  await firstCheckbox.check();
  await secondCheckbox.check();
  assert.equal(await firstCheckbox.isChecked(), true);
  assert.equal(await secondCheckbox.isChecked(), true);

  const firstQuantity = shipmentDrawer.getByRole("spinbutton", { name: "拆单触控主机（KD-SPLIT-A）本次发货数量", exact: true });
  const secondQuantity = shipmentDrawer.getByRole("spinbutton", { name: "拆单触控主机（KD-SPLIT-B）本次发货数量", exact: true });
  assert.equal(await firstQuantity.getAttribute("step"), "0.001", "split-product quantities must retain three decimal places");
  assert.equal(await secondQuantity.getAttribute("step"), "0.001");
  await firstQuantity.fill("3.751");
  await secondQuantity.fill("2.375");
  await shipmentDrawer.getByLabel("物流单号", { exact: true }).fill("TRACK-SPLIT-CREATED");

  const actualFreight = shipmentDrawer.getByRole("spinbutton", { name: "实际运费", exact: true });
  await actualFreight.fill("-0.01");
  await submit.click();
  await shipmentDrawer.getByRole("alert").getByText(/实际运费必须为大于等于0的有效金额/).waitFor();
  assert.equal(apiTrace.creates.length, 0, "invalid actual freight must prevent the create request");
  await actualFreight.fill("18.75");

  await submit.click();
  await shipmentDrawer.getByRole("alert").getByText(/拆单触控主机.*超过待发数量/).waitFor();
  assert.equal(apiTrace.creates.length, 0, "front-end overage validation must prevent the create request");
  assert.equal(await shipmentDrawer.isVisible(), true, "an invalid quantity must keep the shipment form open");

  await firstQuantity.fill("1.125");
  await shipmentDrawer.screenshot({ path: `${screenshotPrefix}-create.png` });
  const sourceReadsBeforeCreate = apiTrace.shipmentContractReads.length;
  await submit.evaluate((element) => {
    element.click();
    element.click();
  });
  await createGate.started;
  assert.equal(apiTrace.creates.length, 1, "repeated shipment submission must send exactly one POST");
  assert.equal(await submit.isDisabled(), true, "the shipment submit action must be disabled while saving");

  const createPayload = apiTrace.creates[0];
  assert.equal(createPayload.contractId, lockedOrder.id);
  assert.equal(createPayload.actualFreight, 18.75, "the POST must contain the entered actual freight as a number");
  assert.equal(createPayload.registrar, TEST_PLATFORM_SESSION.actorName, "the POST must contain the default current-user registrar");
  assert.deepEqual(
    createPayload.items.map((item) => ({
      splitProductLineId: item.splitProductLineId,
      productLineId: item.productLineId,
      quantity: Number(item.quantity),
    })),
    [
      {
        splitProductLineId: splitProducts[0].id,
        productLineId: splitProducts[0].id,
        quantity: 1.125,
      },
      {
        splitProductLineId: splitProducts[1].id,
        productLineId: splitProducts[1].id,
        quantity: 2.375,
      },
    ],
    "the POST must contain the selected split-product ids and each entered quantity",
  );

  createGate.release();
  const savedDrawer = page.getByRole("dialog", { name: "发货详情", exact: true });
  await savedDrawer.waitFor();
  await savedDrawer.getByRole("status").getByText("发货记录已保存。", { exact: true }).waitFor();
  assert.equal(await savedDrawer.getByLabel("实际运费", { exact: true }).inputValue(), "18.75");
  assert.equal(await savedDrawer.getByLabel("实际运费", { exact: true }).getAttribute("readonly"), "");
  assert.equal(await savedDrawer.getByLabel("登记人", { exact: true }).inputValue(), TEST_PLATFORM_SESSION.actorName);
  assert.equal(await savedDrawer.getByLabel("登记人", { exact: true }).getAttribute("readonly"), "");
  const completeButton = savedDrawer.getByRole("button", { name: "完成查看发货详情", exact: true });
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "完成查看发货详情");
  assert.equal(
    await completeButton.evaluate((element) => document.activeElement === element),
    true,
    "the saved detail must move focus to its completion action",
  );
  const savedRows = savedDrawer.getByRole("row");
  const firstSavedRow = savedRows.filter({ hasText: "KD-SPLIT-A" });
  const secondSavedRow = savedRows.filter({ hasText: "KD-SPLIT-B" });
  await firstSavedRow.getByText("2.375", { exact: true }).waitFor();
  await firstSavedRow.getByText("2.625", { exact: true }).waitFor();
  await firstSavedRow.getByText("1.125", { exact: true }).waitFor();
  await secondSavedRow.getByText("2.375", { exact: true }).first().waitFor();
  await secondSavedRow.getByText("0.625", { exact: true }).waitFor();
  await savedDrawer.screenshot({ path: `${screenshotPrefix}-saved.png` });
  await ledger.getByText("TRACK-SPLIT-CREATED", { exact: true }).waitFor();
  await ledger.getByText("1.125 台", { exact: true }).waitFor();
  await ledger.getByText("¥18.75", { exact: true }).waitFor();
  await ledger.getByText(TEST_PLATFORM_SESSION.actorName, { exact: true }).waitFor();
  await assertShipmentProgress(orderDrawer, {
    status: "进行中",
    percentage: 67.5,
    shippedQuantity: 6.75,
    totalQuantity: 10,
  });
  assert.ok(apiTrace.shipmentReads.length > readsBeforeCreate, "a successful create must refresh the current order ledger");
  assert.ok(
    apiTrace.shipmentContractReads.length > sourceReadsBeforeCreate,
    "a successful create must refresh the split-product shipment source",
  );
  assert.equal(apiTrace.creates.length, 1);

  await completeButton.click();
  await savedDrawer.waitFor({ state: "detached" });
  await page.waitForFunction(() => (
    document.activeElement?.getAttribute("data-ai-action") === "orders.ledger.shipping.create"
  ));
  assert.equal(
    await createButton.evaluate((element) => document.activeElement === element),
    true,
    "closing the saved shipment detail must return focus to the order-level create action",
  );

  await createButton.click();
  const refreshedDrawer = page.getByRole("dialog", { name: "新增发货", exact: true });
  await refreshedDrawer.waitFor();
  const refreshedRows = refreshedDrawer.getByRole("row");
  await refreshedRows.filter({ hasText: "KD-SPLIT-A" }).getByText("2.625", { exact: true }).waitFor();
  await refreshedRows.filter({ hasText: "KD-SPLIT-B" }).getByText("0.625", { exact: true }).waitFor();
  await refreshedDrawer.getByRole("button", { name: "关闭新增发货", exact: true }).click();
  await refreshedDrawer.waitFor({ state: "detached" });
  assert.deepEqual(problems, [], "the order-level shipment flow must not emit browser errors or failed requests");

  console.log(JSON.stringify({
    ok: true,
    viewport,
    unlockedShipmentAvailable: true,
    selectedSplitProducts: createPayload.items.length,
    createRequests: apiTrace.creates.length,
    ledgerRefreshes: apiTrace.shipmentReads.length - readsBeforeCreate,
    sourceStatesCovered: ["unmapped", "permission", "empty", "fully-shipped", "error", "recovered"],
    unsavedConfirmation: true,
    refreshedRemainingQuantity: true,
    focusRestored: true,
    shippingViews: ["全部", "未发", "已发", "发货流水"],
    shippingProductCounts: { all: 3, pending: 2, completed: 1 },
    shippingOrderIsolation: true,
    shippingViewLayoutStable: true,
  }));
} finally {
  await browser.close();
}

function makeOrder({ id, name, contractNo, contractLocked }) {
  const productLine = {
    id: "CONTRACT-LINE-A",
    productLineId: "CONTRACT-LINE-A",
    productId: "CONTRACT-PRODUCT-A",
    productName: "合同整机产品",
    label: "合同整机产品",
    kingdeeCode: "KD-CONTRACT-A",
    specModel: "CONTRACT-A",
    brandModel: "迈杰",
    unit: "套",
    quantity: 1,
    salePrice: 10000,
    taxRate: 13,
    amount: 10000,
  };
  return {
    id,
    contractId: id,
    name,
    projectName: name,
    customerId: customer.id,
    customerName: customer.name,
    customerFullName: customer.fullName,
    customerBusinessInfo: customer,
    contractNo,
    contractType: "标准合同",
    signingCompany: "迈杰教育科技有限公司",
    sellerName: "迈杰教育科技有限公司",
    buyerName: customer.fullName,
    signingDate: "2099-01-01",
    contractAmount: 10000,
    projectTotalAmount: 10000,
    productCount: 1,
    owner: "发货验收销售",
    ownerUserId: "shipment-sales",
    businessUserName: "发货验收商务",
    businessUserId: "shipment-business",
    contractWorkflowStage: "拆单",
    contractLocked,
    contractLockedAt: contractLocked ? "2099-01-01T09:00:00+08:00" : "",
    contractLockedBy: contractLocked ? "shipment-sales" : "",
    contractLockedByName: contractLocked ? "发货验收销售" : "",
    splitLocked: true,
    splitLockedAt: "2099-01-01T09:30:00+08:00",
    splitLockedBy: "shipment-sales",
    splitLockedByName: "发货验收销售",
    status: "已签订",
    canEdit: true,
    products: [productLine],
    splitProductLines: splitProducts.map((row) => ({ ...row })),
    contractDetails: {
      productLines: [productLine],
      splitProductLines: splitProducts.map((row) => ({ ...row })),
      delivery: { address: "杭州市订单发货验收路 1 号" },
      attachments: [],
    },
    auxiliaryExpenses: [],
    updatedAt: "2099-01-01T10:00:00+08:00",
  };
}

function makeShipmentProducts(order) {
  const totals = activeShippedTotals(order.id);
  return order.splitProductLines.map((row) => {
    const shippedQuantity = totals.get(row.id) || 0;
    const remainingQuantity = Math.max(0, Number(row.quantity) - shippedQuantity);
    return {
      ...row,
      productLineId: row.id,
      contractQuantity: Number(row.quantity),
      shippedQuantity,
      remainingQuantity,
      fullyShipped: remainingQuantity <= 0,
    };
  });
}

function shipmentContractSummary(order) {
  const shipmentProducts = makeShipmentProducts(order);
  const totalProductQuantity = shipmentProducts.reduce((sum, row) => sum + row.contractQuantity, 0);
  const shippedProductQuantity = shipmentProducts.reduce((sum, row) => sum + row.shippedQuantity, 0);
  const remainingProductQuantity = shipmentProducts.reduce((sum, row) => sum + row.remainingQuantity, 0);
  return {
    ...order,
    shipmentProducts,
    totalProductQuantity,
    shippedProductQuantity,
    remainingProductQuantity,
    fullyShipped: remainingProductQuantity <= 0,
    shipmentStatus: remainingProductQuantity <= 0 ? "已发完" : "待发货",
    shipmentCount: shipments.filter((row) => row.contractId === order.id && row.status !== "已作废").length,
    canShip: Boolean(order.canEdit && remainingProductQuantity > 0),
    shipmentDisabledReason: "",
  };
}

function makeExistingShipment() {
  return {
    id: "SHIPMENT-SPLIT-EXISTING",
    shipmentId: "SHIPMENT-SPLIT-EXISTING",
    contractId: lockedOrder.id,
    contractNo: lockedOrder.contractNo,
    projectName: lockedOrder.name,
    customerName: customer.name,
    shipmentDate: "2099-01-02",
    logisticsCompany: "验收物流",
    trackingNo: "TRACK-SPLIT-EXISTING",
    deliveryAddress: "杭州市订单发货验收路 1 号",
    note: "既有拆单产品发货",
    totalQuantity: 3.25,
    status: "有效",
    canEdit: true,
    attachments: [],
    createdByName: "发货验收销售",
    updatedAt: "2099-01-02T09:00:00+08:00",
    items: [
      {
        ...splitProducts[0],
        productLineId: splitProducts[0].id,
        contractQuantity: splitProducts[0].quantity,
        shippedQuantity: 1.25,
      },
      {
        ...splitProducts[2],
        productLineId: splitProducts[2].id,
        contractQuantity: splitProducts[2].quantity,
        shippedQuantity: 2,
      },
    ],
  };
}

function makeCreatedShipment(payload) {
  const order = lockedOrder;
  const products = new Map(makeShipmentProducts(order).map((row) => [row.productLineId, row]));
  const items = payload.items.map((row) => ({
    ...products.get(row.productLineId),
    productLineId: row.productLineId,
    shippedQuantity: Number(row.quantity),
  }));
  return {
    id: "SHIPMENT-SPLIT-CREATED",
    shipmentId: "SHIPMENT-SPLIT-CREATED",
    contractId: order.id,
    contractNo: order.contractNo,
    projectName: order.name,
    customerName: customer.name,
    shipmentDate: payload.shipmentDate,
    logisticsCompany: payload.logisticsCompany || "",
    trackingNo: payload.trackingNo || "",
    actualFreight: payload.actualFreight ?? null,
    registrar: payload.registrar || "",
    deliveryAddress: payload.deliveryAddress || "",
    note: payload.note || "",
    totalQuantity: items.reduce((sum, row) => sum + Number(row.shippedQuantity), 0),
    status: "有效",
    canEdit: true,
    attachments: [],
    createdByName: "发货验收销售",
    createdAt: "2099-01-03T10:00:00+08:00",
    updatedAt: "2099-01-03T10:00:00+08:00",
    items,
  };
}

function activeShippedTotals(orderId) {
  const totals = new Map();
  for (const shipment of shipments) {
    if (shipment.contractId !== orderId || shipment.status === "已作废") continue;
    for (const row of shipment.items || []) {
      totals.set(row.productLineId, (totals.get(row.productLineId) || 0) + Number(row.shippedQuantity || 0));
    }
  }
  return totals;
}

function responseGate() {
  let markStarted;
  let release;
  return {
    started: new Promise((resolve) => { markStarted = resolve; }),
    response: new Promise((resolve) => { release = resolve; }),
    markStarted: () => markStarted(),
    release: () => release(),
  };
}

async function installSalesMocks(page) {
  await page.route("**/api/production-order-new/crm-parity/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const resource = url.pathname.split("/crm-parity/")[1] || "";
    const method = request.method();
    const response = (body, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
    const paged = (items) => ({
      ok: true,
      items,
      total: items.length,
      page: Number(url.searchParams.get("page") || 1),
      pageSize: Number(url.searchParams.get("pageSize") || 100),
      totalPages: 1,
    });

    if (resource === "permissions/current" && method === "GET") {
      return response({ ok: true, canAccessCrm: true, canManageCrm: true, permission: "admin" });
    }
    if (resource === "contracts" && method === "GET") return response(paged([unlockedOrder, lockedOrder]));
    if (resource === `contracts/${unlockedOrder.id}` && method === "GET") return response({ ok: true, item: unlockedOrder });
    if (resource === `contracts/${lockedOrder.id}` && method === "GET") return response({ ok: true, item: lockedOrder });
    if (resource === "shipment-contracts" && method === "GET") {
      const contractId = url.searchParams.get("contractId") || "";
      apiTrace.shipmentContractReads.push(contractId);
      if (contractId === lockedOrder.id && shipmentSourceMode === "error") {
        return response({ ok: false, message: "拆单产品读取失败" }, 503);
      }
      const rows = [unlockedOrder, lockedOrder]
        .filter((order) => !contractId || order.id === contractId)
        .map((order) => shipmentContractForMode(order, shipmentSourceMode));
      return response(paged(rows));
    }
    if (resource === "shipments" && method === "GET") {
      const contractId = url.searchParams.get("contractId") || "";
      apiTrace.shipmentReads.push(contractId);
      return response(paged(shipments.filter((row) => !contractId || row.contractId === contractId)));
    }
    if (resource === "shipments" && method === "POST") {
      const payload = request.postDataJSON() || {};
      apiTrace.creates.push(structuredClone(payload));
      const item = makeCreatedShipment(payload);
      shipments.unshift(item);
      createGate.markStarted();
      await createGate.response;
      return response({ ok: true, item }, 201);
    }
    if (resource === "company-entities" && method === "GET") return response({ ok: true, items: [] });
    if (resource === "directory/employees" && method === "GET") return response({ ok: true, items: [] });
    if (resource === "customers" && method === "GET") return response({ ...paged([customer]), filterOptions: {} });
    if (resource === `customers/${customer.id}` && method === "GET") return response({ ok: true, item: customer });
    if (resource === "products" && method === "GET") {
      return response({ ...paged([]), categoriesA: [], categoriesB: [], productDomains: [] });
    }
    if (resource === "dealers" && method === "GET") return response({ ok: true, items: [] });
    if (resource === "invoice-applications" && method === "GET") return response(paged([]));
    if (resource === "payment-records" && method === "GET") return response(paged([]));
    if (resource === "expense-records" && method === "GET") return response(paged([]));
    return response({ ok: true, item: null, items: [], total: 0, page: 1, pageSize: 100, totalPages: 1 });
  });
}

async function openOrder(orderPage, order) {
  const row = orderPage.getByRole("row", { name: `打开订单 ${order.name} 详情`, exact: true });
  await row.waitFor();
  await row.click();
  await orderPage.page().getByRole("dialog", { name: order.name, exact: true }).waitFor();
}

async function openShippingStage(orderDrawer) {
  const stages = orderDrawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  const tab = stages.getByRole("tab", { name: /发货$/ });
  await tab.click();
  await orderDrawer.getByRole("tablist", { name: "发货视图", exact: true }).waitFor();
}

async function assertShippingViewTabs(orderDrawer, selectedName) {
  const names = ["全部", "未发", "已发", "发货流水"];
  const tablist = orderDrawer.getByRole("tablist", { name: "发货视图", exact: true });
  await tablist.waitFor();
  const tabs = Object.fromEntries(names.map((name) => [
    name,
    tablist.getByRole("tab", { name, exact: true }),
  ]));
  for (const name of names) {
    await tabs[name].waitFor();
    assert.equal(
      await tabs[name].getAttribute("aria-selected"),
      name === selectedName ? "true" : "false",
      `${selectedName} must be the only selected shipping view`,
    );
  }
  return { names, tablist, tabs };
}

async function selectShippingView(views, selectedName) {
  await views.tabs[selectedName].click();
  for (const name of views.names) {
    assert.equal(
      await views.tabs[name].getAttribute("aria-selected"),
      name === selectedName ? "true" : "false",
      `${selectedName} must be the only selected shipping view after switching`,
    );
  }
}

async function shippingViewPanel(orderDrawer, name) {
  const panel = orderDrawer.getByRole("tabpanel", { name, exact: true });
  await panel.waitFor();
  return panel;
}

async function assertShipmentProductCodes(panel, { visible = [], hidden = [] }) {
  const table = panel.getByRole("table", { name: "当前订单拆单产品发货状态", exact: true });
  await table.waitFor();
  for (const code of visible) {
    await table.getByText(code, { exact: true }).waitFor();
  }
  for (const code of hidden) {
    assert.equal(
      await table.getByText(code, { exact: true }).isVisible().catch(() => false),
      false,
      `${code} must not be visible in the active shipping product view`,
    );
  }
  return table;
}

async function assertShipmentProgress(orderDrawer, {
  status,
  percentage,
  shippedQuantity,
  totalQuantity,
}) {
  const region = orderDrawer.getByRole("region", { name: "订单发货进度", exact: true });
  await region.waitFor();
  await region.getByText(status, { exact: true }).waitFor();
  const remainingQuantity = Math.max(0, Number(totalQuantity) - Number(shippedQuantity));
  const percentageText = `${Number(percentage).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}%`;
  const expectedPrimary = `${formatQuantity(shippedQuantity)}/${formatQuantity(remainingQuantity)}`;
  const expectedPercentage = `（${percentageText}）`;
  const summary = region.locator('[data-ai-field="orders.shipping.progress-summary"]');
  const primaryLine = summary.locator(".contract-workflow__progress-primary");
  const percentageLine = summary.locator(".contract-workflow__progress-percentage");
  await summary.waitFor();
  assert.equal((await primaryLine.textContent()).trim(), expectedPrimary, "the first shipment summary line must show shipped/remaining quantities");
  assert.equal((await percentageLine.textContent()).trim(), expectedPercentage, "the second shipment summary line must show the percentage in full-width parentheses");

  assert.equal(
    await region.getByRole("progressbar").count(),
    0,
    "shipment progress must use the compact quantity summary without a progress bar",
  );
  const accessibleDescription = await summary.getAttribute("aria-label");
  assert.ok(accessibleDescription, "the compact shipment summary must have an accessible description");
  for (const expectedPart of [
    `已发 ${formatQuantity(shippedQuantity)}`,
    `未发 ${formatQuantity(remainingQuantity)}`,
    percentageText,
  ]) {
    assert.ok(
      accessibleDescription.includes(expectedPart),
      `the compact shipment summary must describe ${expectedPart}`,
    );
  }

  const layout = await summary.evaluate((element) => {
    const primaryElement = element.querySelector(".contract-workflow__progress-primary");
    const percentageElement = element.querySelector(".contract-workflow__progress-percentage");
    const primary = primaryElement?.getBoundingClientRect();
    const percentage = percentageElement?.getBoundingClientRect();
    const textWidth = (target) => {
      if (!target) return 0;
      const range = document.createRange();
      range.selectNodeContents(target);
      return range.getBoundingClientRect().width;
    };
    return {
      clientWidth: element.clientWidth,
      scrollWidth: element.scrollWidth,
      primary: primary && { top: primary.top, bottom: primary.bottom, textWidth: textWidth(primaryElement) },
      percentage: percentage && { top: percentage.top, bottom: percentage.bottom, textWidth: textWidth(percentageElement) },
    };
  });
  assert.ok(
    layout.scrollWidth <= layout.clientWidth + 1,
    "the compact shipment summary must not overflow horizontally",
  );
  assert.ok(
    Math.max(layout.primary?.textWidth || 0, layout.percentage?.textWidth || 0) < 128,
    "the compact shipment summary text must be narrower than the removed progress bar",
  );
  assert.ok(layout.primary && layout.percentage, "both shipment summary lines must have measurable layout boxes");
  assert.ok(
    layout.primary.bottom <= layout.percentage.top + 1,
    "the shipped/remaining quantities must occupy the first line and the percentage must occupy the second line",
  );
}

function formatQuantity(value) {
  return Number(value).toLocaleString("zh-CN", { maximumFractionDigits: 3 });
}

async function assertShipmentInformationFields(shipmentDrawer) {
  const fields = {
    logisticsCompany: shipmentDrawer.getByLabel("物流公司", { exact: true }),
    trackingNo: shipmentDrawer.getByLabel("物流单号", { exact: true }),
    actualFreight: shipmentDrawer.getByLabel("实际运费", { exact: true }),
    shipmentDate: shipmentDrawer.getByLabel("发货日期", { exact: true }),
    registrar: shipmentDrawer.getByLabel("登记人", { exact: true }),
  };
  for (const field of Object.values(fields)) await field.waitFor();

  assert.equal(await fields.actualFreight.getAttribute("type"), "number");
  assert.equal(await fields.actualFreight.getAttribute("min"), "0");
  assert.equal(await fields.actualFreight.getAttribute("step"), "0.01");
  assert.equal(
    await fields.registrar.inputValue(),
    TEST_PLATFORM_SESSION.actorName,
    "the registrar must default to the current signed-in user",
  );

  const boxes = Object.fromEntries(await Promise.all(Object.entries(fields).map(async ([key, field]) => [
    key,
    await field.boundingBox(),
  ])));
  for (const [key, box] of Object.entries(boxes)) assert.ok(box, `${key} must be measurable`);
  const sameRow = (left, right) => Math.abs(boxes[left].y - boxes[right].y) <= 1.5;
  assert.ok(sameRow("logisticsCompany", "trackingNo") && sameRow("trackingNo", "actualFreight"), "物流公司、物流单号、实际运费必须在第一行");
  assert.ok(boxes.logisticsCompany.x < boxes.trackingNo.x && boxes.trackingNo.x < boxes.actualFreight.x, "第一行字段顺序必须为物流公司、物流单号、实际运费");
  assert.ok(sameRow("shipmentDate", "registrar"), "发货日期、登记人必须在第二行");
  assert.ok(boxes.shipmentDate.x < boxes.registrar.x, "第二行字段顺序必须为发货日期、登记人");
  assert.ok(boxes.shipmentDate.y > boxes.logisticsCompany.y + boxes.logisticsCompany.height, "第二行必须位于第一行下方");
}

async function assertEmptyShipmentProductView(panel, emptyText, hiddenCodes) {
  await panel.getByRole("status").getByText(emptyText, { exact: true }).waitFor();
  for (const code of hiddenCodes) {
    assert.equal(
      await panel.getByText(code, { exact: true }).isVisible().catch(() => false),
      false,
      `${code} from another order must not leak into the empty shipping product view`,
    );
  }
}

async function shippingViewLayout(tablist, panel, createButton) {
  const [tablistBox, panelBox, createBox] = await Promise.all([
    tablist.boundingBox(),
    panel.boundingBox(),
    createButton.boundingBox(),
  ]);
  assert.ok(tablistBox && panelBox && createBox, "shipping view layout targets must be measurable");
  return { tablistBox, panelBox, createBox };
}

async function assertShippingViewLayout(expected, tablist, panel, createButton) {
  const actual = await shippingViewLayout(tablist, panel, createButton);
  for (const [label, before, after, keys] of [
    ["shipping tablist", expected.tablistBox, actual.tablistBox, ["x", "y", "width", "height"]],
    ["shipping content panel", expected.panelBox, actual.panelBox, ["x", "y", "width"]],
    ["create shipment action", expected.createBox, actual.createBox, ["x", "y", "width", "height"]],
  ]) {
    for (const key of keys) {
      assert.ok(
        Math.abs(before[key] - after[key]) <= 1.5,
        `${label} ${key} must not jump while switching shipping views`,
      );
    }
  }
}

async function closeOrder(orderDrawer) {
  await orderDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await orderDrawer.waitFor({ state: "detached" });
}

async function assertTopRightAction(orderDrawer, action) {
  const [headingBox, actionBox] = await Promise.all([
    orderDrawer.getByRole("heading", { name: "发货产品", exact: true }).boundingBox(),
    action.boundingBox(),
  ]);
  assert.ok(headingBox && actionBox, "the shipping ledger header and create action must be measurable");
  assert.ok(actionBox.x > headingBox.x + headingBox.width, "the create action must be on the right of the ledger title");
  assert.ok(
    Math.abs((actionBox.y + actionBox.height / 2) - (headingBox.y + headingBox.height / 2)) <= 30,
    "the create action must remain in the ledger header row",
  );
}

async function assertCreateDisabled(orderDrawer, action, reason) {
  await orderDrawer.getByText(reason, { exact: true }).waitFor();
  assert.equal(await action.isDisabled(), true, `${reason}时必须禁用新增发货`);
  const reasonId = await action.getAttribute("aria-describedby");
  assert.ok(reasonId, `${reason}时禁用按钮必须关联可见原因`);
  assert.equal(
    await orderDrawer.locator(`#${cssEscape(reasonId)}`).textContent().then((value) => value.trim()),
    reason,
  );
}

function shipmentContractForMode(order, mode) {
  const summary = shipmentContractSummary(order);
  if (order.id !== lockedOrder.id) return summary;
  if (mode === "permission") {
    return { ...summary, canEdit: false, canShip: false, shipmentDisabledReason: "当前账号无发货权限" };
  }
  if (mode === "unmapped") {
    return {
      ...summary,
      shippedProductQuantity: 0,
      remainingProductQuantity: summary.totalProductQuantity,
      fullyShipped: false,
      canShip: false,
      shipmentDisabledReason: "历史发货待对账",
    };
  }
  if (mode === "empty") {
    return {
      ...summary,
      shipmentProducts: [],
      totalProductQuantity: 0,
      shippedProductQuantity: 0,
      remainingProductQuantity: 0,
      canShip: false,
      shipmentDisabledReason: "暂无可发货的拆单产品",
    };
  }
  if (mode === "fully-shipped") {
    return {
      ...summary,
      shipmentProducts: summary.shipmentProducts.map((row) => ({
        ...row,
        shippedQuantity: row.contractQuantity,
        remainingQuantity: 0,
        fullyShipped: true,
      })),
      shippedProductQuantity: summary.totalProductQuantity,
      remainingProductQuantity: 0,
      fullyShipped: true,
      canShip: false,
      shipmentDisabledReason: "拆单产品已全部发货",
    };
  }
  return summary;
}

function cssEscape(value) {
  return String(value).replace(/([!"#$%&'()*+,./:;<=>?@[\\\]^`{|}~])/g, "\\$1");
}
