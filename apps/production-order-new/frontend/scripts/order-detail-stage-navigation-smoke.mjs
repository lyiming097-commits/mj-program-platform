import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const previewHostname = new URL(baseUrl).hostname;
const isLocalPreview = ["127.0.0.1", "localhost", "[::1]"].includes(previewHostname);
const previewWebSocketWarning = new RegExp(`^WebSocket connection to 'ws://${previewHostname.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}/production-order-new/__preview/ws/production-order-new\\?token=[\\w-]+' failed: Connection closed before receiving a handshake response$`);
const executablePath = process.env.CHROMIUM_PATH || undefined;
const stageScreenshotDir = process.env.STAGE_SCREENSHOT_DIR || "";
const previewTransportWarnings = [];
const cardHitChecks = [];
const viewport = { width: 1440, height: 900 };
const workflowGroups = [
  { id: "application", label: "订单申请", stages: ["application"] },
  { id: "entry", label: "订单确认", stages: ["contract"] },
  { id: "contract-split", label: "订单确认后的拆单主线与独立合同录入", stages: ["agreements", "split"] },
  { id: "design", label: "设计定制", stages: ["design"] },
  { id: "procurement", label: "采购备料", stages: ["procurement"] },
  { id: "production", label: "计划生产", stages: ["production"] },
  { id: "shipping", label: "发货", stages: ["shipping"] },
  { id: "fulfillment", label: "开票、收款、费用登记", stages: ["invoice", "payment", "expense"] },
  { id: "archive", label: "归档", stages: ["archive"] },
];
const stages = [
  { id: "application", label: "订单申请", heading: "订单信息" },
  { id: "contract", label: "订单确认", heading: "订单信息" },
  { id: "agreements", label: "合同录入", heading: "关联合同（0）" },
  { id: "split", label: "拆单", heading: "合同产品" },
  { id: "production", label: "计划生产", heading: "生产进度" },
  { id: "shipping", label: "发货", heading: "发货产品" },
  { id: "invoice", label: "开票", heading: "待开票" },
  { id: "payment", label: "收款", heading: "待收款" },
  { id: "expense", label: "费用登记", heading: "待登记" },
];
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  if (stageScreenshotDir) await mkdir(stageScreenshotDir, { recursive: true });
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const problems = [];
  const contractDetailReads = [];
  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  const platformCalls = await installPlatformApiMocks(page);
  const contractRecord = {
    ...smokeData.crmContract,
    canEdit: true,
    contractLocked: false,
    totalProductQuantity: 2,
    shippedProductQuantity: 0,
    invoiceCompletedAmount: 0,
    invoicePendingAmount: 0,
    paymentCompletedAmount: 0,
    expenseCompletedAmount: 0,
    contractDetails: {
      productLines: [],
      attachments: [],
    },
    splitProductLines: [],
  };
  await page.route(url => url.pathname === "/api/production-order-new/crm-parity/contracts"
    || url.pathname.startsWith("/api/production-order-new/crm-parity/contracts/"), async (route) => {
    const path = new URL(route.request().url()).pathname.replace(/\/+$/, "");
    if (route.request().method() !== "GET") return route.fallback();
    if (path === "/api/production-order-new/crm-parity/contracts") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ ok: true, items: [contractRecord], total: 1, page: 1, pageSize: 20, totalPages: 1 }),
      });
    }
    contractDetailReads.push(path);
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true, item: contractRecord }),
    });
  });

  await page.route("**/api/production-order-new/sales-orders/*/execution", route => route.fulfill({
    contentType: "application/json", body: JSON.stringify({ item: { id: contractRecord.id, orderNumber: "DD-NAVIGATION", lifecycle: "preorder", lifecycleLabel: "预订单", productionStatus: "pending", contracts: [], contractCount: 0, canManage: false, business: {}, history: [], completionBlockers: [] } }),
  }));
  page.on("console", (message) => {
    if (!["warning", "error"].includes(message.type())) return;
    const text = message.text();
    const knownPreviewTransport = isLocalPreview && (
      text === "[vite] failed to connect to websocket (Error: WebSocket closed without opened.). "
      || previewWebSocketWarning.test(text)
    );
    if (knownPreviewTransport) previewTransportWarnings.push("preview HMR websocket handshake closed");
    else problems.push(`console: ${text}`);
  });
  page.on("pageerror", (error) => {
    if (isLocalPreview && error.message === "WebSocket closed without opened.") previewTransportWarnings.push(error.message);
    else problems.push(`pageerror: ${error.message}`);
  });
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const orderRow = page.getByRole("row", { name: `打开订单 ${smokeData.crmContract.name} 详情`, exact: true });
  await orderRow.waitFor();
  await orderRow.click();

  const drawer = page.getByRole("dialog", { name: smokeData.crmContract.name, exact: true });
  await drawer.waitFor();
  const stageTabs = drawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  const stageBody = drawer.locator('[data-ai-component="sales-order-detail-stage-body"]');
  await stageTabs.waitFor();
  assert.equal(contractDetailReads.at(-1), `/api/production-order-new/crm-parity/contracts/${contractRecord.id}`, "stage navigation must load complete order details instead of falling back to a list row");
  await stageBody.waitFor();
  await assertWorkflowGroups(drawer);
  await assertWorkflowLayout(page, drawer, viewport.width);
  await assertCardClickTargets(page, drawer, stageTabs, viewport.width);
  await page.setViewportSize({ width: 1024, height: 768 });
  await assertWorkflowLayout(page, drawer, 1024);
  await assertCardClickTargets(page, drawer, stageTabs, 1024);
  await resetWorkflowScroll(drawer);
  await captureStageScreenshot(drawer, "grouped-stages-1024");
  await page.setViewportSize(viewport);
  await assertWorkflowLayout(page, drawer, viewport.width);

  assert.deepEqual(
    await stageTabs.getByRole("tab").evaluateAll((tabs) => tabs.map((tab) => tab.querySelector(".contract-workflow__label")?.textContent?.trim())),
    stages.map((stage) => stage.label),
    "the order application and existing business entries should remain independently available within the requested stage groups",
  );
  for (const label of ["备料", "装配", "检验", "入库"]) {
    assert.equal(await stageTabs.getByRole("tab", { name: label, exact: true }).count(), 0, `${label} should remain hidden`);
  }

  for (const stage of stages) {
    const tab = stageTab(stageTabs, stage.label);
    assert.equal(await tab.isDisabled(), false, `${stage.label} should be directly available without a previous-stage prerequisite`);
    assert.equal(await tab.getAttribute("aria-disabled"), "false", `${stage.label} should expose its available state`);
  }

  const splitStage = stageTabs.locator('[data-workflow-stage="split"]');
  await splitStage.getByText("未开始", { exact: true }).waitFor();
  assert.equal(
    await splitStage.locator(".contract-workflow__step--pending").count(),
    1,
    "an unstarted split stage must remain pending",
  );
  await assertStage(drawer, stageTabs, page, stages.find(stage => stage.id === "contract"));
  assert.equal(await drawer.getByRole("tablist", { name: "合同信息页签", exact: true }).count(), 0, "the merged order form must not regain its removed secondary tabs");
  await captureStageScreenshot(drawer, "contract");

  const applicationTab = stageTab(stageTabs, "订单申请");
  await applicationTab.focus();
  await applicationTab.press("Space");
  await assertStage(drawer, stageTabs, page, stages.find(stage => stage.id === "application"));
  assert.equal(await applicationTab.evaluate(element => document.activeElement === element), true, "Space activation must retain focus on the full stage card");
  await stageTab(stageTabs, "订单确认").press("Space");
  await assertStage(drawer, stageTabs, page, stages.find(stage => stage.id === "contract"));

  const contractTab = stageTab(stageTabs, "订单确认");
  await contractTab.focus();
  await page.keyboard.press("Tab");
  const agreementTab = stageTab(stageTabs, "合同录入");
  assert.equal(await agreementTab.evaluate((element) => document.activeElement === element), true, "Tab moves from order review to the upper contract-entry card");
  await page.keyboard.press("Tab");
  const splitTab = stageTab(stageTabs, "拆单");
  assert.equal(await splitTab.evaluate((element) => document.activeElement === element), true, "Tab follows the visual order from upper contract entry to splitting");
  await page.keyboard.press("Shift+Tab");
  assert.equal(await agreementTab.evaluate((element) => document.activeElement === element), true, "Shift+Tab returns to the upper contract-entry card");
  await page.keyboard.press("Tab");
  await splitTab.press("Enter");
  await assertStage(drawer, stageTabs, page, stages.find(stage => stage.id === "split"));
  await assertDockedTopTabs(
    stageBody,
    drawer.getByRole("tablist", { name: "拆单视图", exact: true }),
    "拆单",
  );
  await captureStageScreenshot(drawer, "split");
  await assertSplitWorkspaceTabs(page, drawer);

  const pageScrollBefore = await page.evaluate(() => window.scrollY);
  for (const stage of stages.filter((item) => !["contract", "split"].includes(item.id))) {
    const tab = stageTab(stageTabs, stage.label);
    await tab.focus();
    await tab.press("Enter");
    await assertStage(drawer, stageTabs, page, stage);
    assert.equal(await tab.evaluate((element) => document.activeElement === element), true, `${stage.label} should retain keyboard focus after activation`);
    if (stage.id === "shipping") {
      await assertDockedTopTabs(
        stageBody,
        drawer.getByRole("tablist", { name: "发货视图", exact: true }),
        "发货",
      );
      await captureStageScreenshot(drawer, "shipping");
    } else if (["invoice", "payment", "expense"].includes(stage.id)) {
      const financeStage = {
        invoice: { noun: "开票", labels: ["待开票", "已开票", "开票流水"] },
        payment: { noun: "收款", labels: ["待收款", "已收款", "收款流水"] },
        expense: { noun: "费用", labels: ["待登记", "已登记", "费用流水"] },
      }[stage.id];
      const financeTabs = drawer.getByRole("tablist", { name: `${financeStage.noun}视图`, exact: true });
      await assertDockedTopTabs(stageBody, financeTabs, financeStage.noun);
      await assertFinanceStageTabs(page, stageBody, financeTabs, {
        kind: stage.id,
        labels: financeStage.labels,
      });
      await captureStageScreenshot(drawer, stage.id);
    } else {
      await assertPlainStageInset(stageBody, stage.label);
    }
    assert.equal(await page.evaluate(() => window.scrollY), pageScrollBefore, `${stage.label} should not scroll the page`);
  }

  for (const [key, label] of [["invoice", "开票"], ["payment", "收款"], ["expense", "费用登记"]]) {
    const stage = stageTabs.locator(`[data-workflow-stage="${key}"]`);
    await stage.getByText("未开始", { exact: true }).waitFor();
    assert.equal(
      await stage.locator(".contract-workflow__step--pending").count(),
      1,
      `${label} must remain pending before it has independent business data`,
    );
    assert.equal(await stage.locator(".contract-workflow__status-placeholder").count(), 0, `${label} must not reserve an empty status badge slot`);
  }
  await assertDraftNavigationProtection(page, drawer, stageTabs);

  assert.ok(platformCalls.appSession > 0, "the test should use the platform session flow");
  assert.equal(telemetry.workspacePuts.length, 0, "navigation must not write retired workspace data");
  assert.equal(telemetry.requests.filter((request) => request.method !== "GET").length, 0, "navigation must not mutate data");
  assert.deepEqual(problems, [], "navigation should not emit browser errors or failed requests");

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });

  contractRecord.contractLocked = true;
  contractRecord.contractAmount = 240.0000000001;
  contractRecord.invoiceCompletedAmount = 0;
  contractRecord.invoicePendingAmount = 20;
  contractRecord.paymentCompletedAmount = 240;
  contractRecord.expenseCompletedAmount = 30;
  await page.reload({ waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const updatedOrderRow = page.getByRole("row", { name: `打开订单 ${smokeData.crmContract.name} 详情`, exact: true });
  await updatedOrderRow.waitFor();
  await updatedOrderRow.click();
  const lockedDrawer = page.getByRole("dialog", { name: smokeData.crmContract.name, exact: true });
  await lockedDrawer.waitFor();
  const lockedStageTabs = lockedDrawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  await lockedStageTabs.locator('[data-workflow-stage="contract"]').getByText("已核验", { exact: true }).waitFor();
  const lockedSplitStage = lockedStageTabs.locator('[data-workflow-stage="split"]');
  await lockedSplitStage.getByText("未开始", { exact: true }).waitFor();
  assert.equal(
    await lockedSplitStage.locator(".contract-workflow__step--pending").count(),
    1,
    "contract completion must not manufacture split-stage progress",
  );
  await assertWorkflowStageStatus(lockedStageTabs, "invoice", "开票", "进行中", "current");
  await assertWorkflowStageStatus(lockedStageTabs, "payment", "收款", "已完成", "completed");
  await assertWorkflowStageStatus(lockedStageTabs, "expense", "费用登记", "进行中", "current");
  await assertWorkflowGroups(lockedDrawer);
  await lockedDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await lockedDrawer.waitFor({ state: "detached" });

  console.log(JSON.stringify({
    ok: true,
    viewport,
    checkedWidths: [1440, 1024],
    groups: workflowGroups.map((group) => group.label),
    stages: stages.map((stage) => stage.label),
    defaultStage: "订单确认",
    parallelStageGroups: true,
    parallelBranchesStacked: true,
    independentTerminalContractBranch: true,
    mainNodesShareFlowCenterline: true,
    contractEntryAboveSplit: true,
    productionAndStockRoutesSymmetric: true,
    sharedProductionStockForkAndJoin: true,
    directSplitProcurementBranch: true,
    designAndDirectProcurementRoutesSymmetric: true,
    connectorEndpointsMatchCardCenters: true,
    fullCardCornerClicks: cardHitChecks,
    stockShippingBranch: true,
    readableCardsWithInternalScroll: true,
    untrackedStagesHaveNoInventedProgress: true,
    draftNavigationProtection: true,
    allStageViewsAvailable: true,
    keyboardActivation: true,
    keyboardSpaceActivation: true,
    splitWorkspaceTabs: true,
    dockedSecondaryTabs: true,
    financeSecondaryTabKeyboard: true,
    financeSecondaryTabScrollStable: true,
    platformSessionCalls: platformCalls.appSession,
    mutationRequests: 0,
    previewTransportWarnings,
  }));
} finally {
  await browser.close();
}

function stageTab(tablist, label) {
  return tablist.getByRole("tab", { name: label, exact: true });
}

async function resetWorkflowScroll(drawer) {
  await drawer.getByRole("region", { name: "订单业务状态", exact: true }).evaluate(async root => {
    for (const element of [root, ...root.querySelectorAll("*")]) {
      if (element.scrollWidth > element.clientWidth && /auto|scroll/.test(getComputedStyle(element).overflowX)) element.scrollLeft = 0;
    }
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  });
}

async function clickCardPoint(page, card, corner) {
  await card.scrollIntoViewIfNeeded();
  const box = await card.boundingBox();
  assert.ok(box && box.width >= 96 - 0.5 && box.height >= 24, "a stage card must retain a readable pointer target");
  const x = corner.endsWith("right") ? box.x + box.width - 6 : box.x + 6;
  const y = corner.startsWith("bottom") ? box.y + box.height - 6 : box.y + 6;
  await page.mouse.click(x, y);
}

async function assertCardClickTargets(page, drawer, tablist, width) {
  const targets = ["application", "contract", "agreements", "shipping", "expense"];
  for (const key of targets) {
    const stage = stages.find(item => item.id === key);
    const reset = stages.find(item => item.id === (key === "contract" ? "application" : "contract"));
    for (const corner of ["top-left", "top-right", "bottom-left", "bottom-right"]) {
      await stageTab(tablist, reset.label).click();
      await assertSelectedStage(tablist, reset.label, "corner checks must start from another stage");
      await clickCardPoint(page, tablist.locator(`[data-workflow-stage="${key}"]`), corner);
      await assertStage(drawer, tablist, page, stage);
      cardHitChecks.push({ width, stage: key, point: corner });
    }
  }
  for (const key of ["payment", "expense"]) {
    await stageTab(tablist, "订单确认").click();
    const summary = tablist.locator(`[data-workflow-stage="${key}"] .contract-workflow__progress-summary`);
    await summary.scrollIntoViewIfNeeded();
    const box = await summary.boundingBox();
    assert.ok(box && box.width > 0 && box.height > 0, `${key} must retain a visible amount summary`);
    const target = await page.evaluate(({ x, y }) => {
      const element = document.elementFromPoint(x, y);
      return { tag: element?.tagName, text: element?.textContent?.trim(), stage: element?.closest('[data-workflow-stage]')?.dataset.workflowStage };
    }, { x: box.x + box.width / 2, y: box.y + box.height / 2 });
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    try {
      await assertStage(drawer, tablist, page, stages.find(item => item.id === key));
    } catch (error) {
      if (stageScreenshotDir) {
        await page.screenshot({ path: `${stageScreenshotDir}/summary-click-${width}-${key}-failure.png` });
        await writeFile(`${stageScreenshotDir}/summary-click-${width}-${key}-failure.json`, JSON.stringify({ box, target, active: await tablist.locator('[aria-selected="true"]').getAttribute('aria-label') }, null, 2));
      }
      throw error;
    }
    cardHitChecks.push({ width, stage: key, point: "amount-summary" });
  }
  const workflow = drawer.getByRole("region", { name: "订单业务状态", exact: true });
  await workflow.locator('[data-workflow-stage="archive"]').scrollIntoViewIfNeeded();
  const archiveReachability = await workflow.evaluate(root => {
    const scroller = root.querySelector(".contract-workflow__scroll");
    const viewport = scroller.getBoundingClientRect();
    const archive = root.querySelector('[data-workflow-stage="archive"]').getBoundingClientRect();
    return { viewportLeft: viewport.left, viewportRight: viewport.right, archiveLeft: archive.left, archiveRight: archive.right, scrollLeft: scroller.scrollLeft, clientWidth: scroller.clientWidth, scrollWidth: scroller.scrollWidth, documentWidth: document.documentElement.scrollWidth };
  });
  assert.ok(archiveReachability.archiveLeft >= archiveReachability.viewportLeft - 1 && archiveReachability.archiveRight <= archiveReachability.viewportRight + 1, `${width}px internal scrolling must reveal the final archive card`);
  if (archiveReachability.scrollWidth > archiveReachability.clientWidth + 1) assert.ok(archiveReachability.scrollLeft > 0, `${width}px navigation must scroll within its own viewport to reach the archive card`);
  assert.ok(archiveReachability.documentWidth <= width + 1, "reaching the final card must not create page-level horizontal scrolling");
  if (stageScreenshotDir) await captureStageScreenshot(drawer, `stage-cards-${width}-right`);
  await stageTab(tablist, "订单确认").click();
  await resetWorkflowScroll(drawer);
}

async function assertWorkflowGroups(drawer) {
  const workflow = drawer.getByRole("region", { name: "订单业务状态", exact: true });
  assert.deepEqual(
    await workflow.locator("[data-workflow-group]").evaluateAll((groups) => groups.map((group) => group.dataset.workflowGroup)),
    workflowGroups.map((group) => group.id),
    "the workflow must show exactly nine ordered stage groups",
  );
  for (const group of workflowGroups) {
    const container = workflow.locator(`[data-workflow-group="${group.id}"]`);
    assert.deepEqual(
      await container.locator("[data-workflow-stage]").evaluateAll((items) => items.map((item) => item.dataset.workflowStage)),
      group.stages,
      `${group.label} must contain only its own business entries`,
    );
  }
  for (const [key, label] of [["design", "设计定制"], ["procurement", "采购备料"]]) {
    const stage = workflow.locator(`[data-workflow-stage="${key}"]`);
    await stage.getByText(label, { exact: true }).waitFor();
    await stage.getByText("暂无记录", { exact: true }).waitFor();
    assert.equal(await stage.getByRole("tab").count(), 0, `${label} has no existing workspace and must not expose a nonfunctional tab`);
    assert.equal(await stage.locator("button, a, [tabindex='0']").count(), 0, `${label} must remain a noninteractive stage indicator`);
    assert.equal(await stage.locator('[data-workflow-state="completed"], [data-workflow-state="current"]').count(), 0, `${label} must not claim a completed or active state without business records`);
    assert.equal(await stage.getByText(/^(已完成|进行中|未开始)$/).count(), 0, `${label} must describe missing records instead of inventing progress`);
  }
  assert.equal(await workflow.locator('[data-workflow-stage="archive"]').getByRole("tab").count(), 0, "archiving must remain a confirmed action rather than a workspace tab");
  const statusText = await workflow.locator(".contract-workflow__status").evaluateAll((items) => items.map((item) => {
    const rect = item.getBoundingClientRect();
    return { width: rect.width, height: rect.height, clip: getComputedStyle(item).clip };
  }));
  assert.ok(statusText.length > 0 && statusText.every(item => item.width <= 1 && item.height <= 1 && item.clip !== "auto"), "stage statuses must remain available to assistive technology without visible text badges");
}

async function assertWorkflowLayout(page, drawer, width) {
  const workflow = drawer.getByRole("region", { name: "订单业务状态", exact: true });
  await resetWorkflowScroll(drawer);
  const layout = await workflow.evaluate(async (root) => {
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const bounds = (element) => {
      const rect = element.getBoundingClientRect();
      return { left: rect.left, right: rect.right, top: rect.top, bottom: rect.bottom, width: rect.width, height: rect.height };
    };
    const sampleConnectorPath = (connector) => {
      const path = connector.querySelector("path");
      if (!path?.getTotalLength || !path.getScreenCTM()) return [];
      const length = path.getTotalLength(), matrix = path.getScreenCTM();
      return Array.from({ length: 201 }, (_, index) => {
        const point = path.getPointAtLength(length * index / 200);
        const screen = new DOMPoint(point.x, point.y).matrixTransform(matrix);
        return { x: screen.x, y: screen.y };
      });
    };
    const track = root.querySelector(".contract-workflow__track");
    const trackBox = bounds(track);
    const stockConnector = root.querySelector('[data-workflow-connector="stock-shipping"]');
    const stockPath = stockConnector?.matches("path, polyline, line") ? stockConnector : stockConnector?.querySelector("path, polyline, line");
    let stockPoints = [];
    if (stockPath?.getTotalLength && stockPath.getScreenCTM()) {
      const length = stockPath.getTotalLength();
      const matrix = stockPath.getScreenCTM();
      const sampleCount = Math.max(2, Math.ceil(length / 2) + 1);
      stockPoints = Array.from({ length: sampleCount }, (_, index) => {
        const point = stockPath.getPointAtLength(length * index / (sampleCount - 1));
        const screen = new DOMPoint(point.x, point.y).matrixTransform(matrix);
        return { x: screen.x, y: screen.y };
      });
    }
    const reviewContractConnector = root.querySelector('[data-workflow-connector="review-contract"]');
    const reviewContractPath = reviewContractConnector?.querySelector('path');
    let reviewContractPoints = [];
    if (reviewContractPath?.getTotalLength && reviewContractPath.getScreenCTM()) {
      const length = reviewContractPath.getTotalLength();
      const matrix = reviewContractPath.getScreenCTM();
      reviewContractPoints = Array.from({ length: 101 }, (_, index) => {
        const point = reviewContractPath.getPointAtLength(length * index / 100);
        const screen = new DOMPoint(point.x, point.y).matrixTransform(matrix);
        return { x: screen.x, y: screen.y };
      });
    }
    const stockOrigin = root.querySelector('[data-workflow-connector="stock-origin"]');
    const splitProcurement = root.querySelector('[data-workflow-connector="split-procurement"]');
    const splitProcurementEnd = root.querySelector('[data-workflow-connector="split-procurement-end"]');
    const agreements = root.querySelector('[data-workflow-stage="agreements"]');
    return {
      viewport: window.innerWidth,
      documentWidth: document.documentElement.scrollWidth,
      root: bounds(root),
      content: { ...trackBox, width: Math.max(trackBox.width, track.scrollWidth), right: trackBox.left + Math.max(trackBox.width, track.scrollWidth) },
      scrollContainers: [root, ...root.querySelectorAll("*")].filter(element => element.scrollWidth > element.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(element).overflowX)).map(element => ({ ...bounds(element), clientWidth: element.clientWidth, scrollWidth: element.scrollWidth })),
      stockShipping: stockConnector ? { decorative: Boolean(stockConnector.closest('[aria-hidden="true"]')), pointerEvents: getComputedStyle(stockConnector).pointerEvents, focusable: stockConnector.matches('button, a, [tabindex="0"]') || Boolean(stockConnector.querySelector('button, a, [tabindex="0"]')), points: stockPoints } : null,
      stockOrigin: stockOrigin ? bounds(stockOrigin) : null,
      splitProcurement: splitProcurement ? { decorative: Boolean(splitProcurement.closest('[aria-hidden="true"]')), pointerEvents: getComputedStyle(splitProcurement).pointerEvents, focusable: splitProcurement.matches('button, a, [tabindex="0"]') || Boolean(splitProcurement.querySelector('button, a, [tabindex="0"]')), points: sampleConnectorPath(splitProcurement), end: splitProcurementEnd ? bounds(splitProcurementEnd) : null } : null,
      reviewContract: reviewContractConnector ? { decorative: reviewContractConnector.getAttribute('aria-hidden'), pointerEvents: getComputedStyle(reviewContractConnector).pointerEvents, points: reviewContractPoints } : null,
      contractRightArm: agreements ? getComputedStyle(agreements, '::after').content : null,
      groups: [...root.querySelectorAll("[data-workflow-group]")].map((group) => ({
        id: group.dataset.workflowGroup,
        ...bounds(group),
        connectors: [...group.querySelectorAll("[data-workflow-connector]")].map((connector) => ({
          kind: connector.dataset.workflowConnector,
          decorative: connector.getAttribute("aria-hidden"),
          points: sampleConnectorPath(connector),
          ...bounds(connector),
        })),
        stages: [...group.querySelectorAll("[data-workflow-stage]")].map((stage) => ({
          id: stage.dataset.workflowStage,
          ...bounds(stage),
          text: [...stage.querySelectorAll(".contract-workflow__label, .contract-workflow__empty-status, .contract-workflow__flag, .contract-workflow__progress-primary, .contract-workflow__progress-percentage")].map((element) => ({ value: element.textContent.trim(), ...bounds(element) })),
        })),
      })),
    };
  });
  if (stageScreenshotDir) {
    await workflow.screenshot({ path: `${stageScreenshotDir}/workflow-${width}.png` });
    await writeFile(`${stageScreenshotDir}/workflow-${width}-geometry.json`, `${JSON.stringify(layout, null, 2)}\n`);
  }
  assert.equal(layout.viewport, width);
  assert.ok(layout.documentWidth <= width + 1, `${width}px desktop must not acquire page-level horizontal scrolling`);
  assert.ok(layout.root.left >= -1 && layout.root.right <= width + 1, `${width}px workflow must fit inside the visible drawer`);
  if (layout.content.right > layout.root.right + 1) {
    assert.ok(layout.scrollContainers.length > 0, `${width}px workflow content must use internal horizontal scrolling when its cards exceed the viewport`);
    assert.ok(layout.scrollContainers.every(container => container.left >= layout.root.left - 1 && container.right <= layout.root.right + 1), `${width}px internal scroll viewport must stay inside the workflow`);
  }
  for (const [index, group] of layout.groups.entries()) {
    assert.ok(group.width > 0 && group.height > 0, `${group.id} must have visible layout at ${width}px`);
    assert.ok(group.left >= layout.content.left - 1 && group.right <= layout.content.right + 1, `${group.id} must stay inside the internally scrollable workflow track at ${width}px`);
    if (index > 0) assert.ok(group.left >= layout.groups[index - 1].right - 1, `${group.id} must follow the previous group without overlap at ${width}px`);
    for (const stage of group.stages) {
      const minimumCardWidth = stage.id === "archive" ? 72 : 96;
      assert.ok(stage.width >= minimumCardWidth - 0.5 && stage.height > 0, `${stage.id} must retain at least ${minimumCardWidth}px of readable card width at ${width}px (received ${stage.width}px)`);
      assert.ok(stage.left >= group.left - 1 && stage.right <= group.right + 1, `${stage.id} must stay inside its own stage group at ${width}px`);
      for (const text of stage.text) {
        assert.ok(text.left >= stage.left - 1 && text.right <= stage.right + 1, `${stage.id} text “${text.value}” must fit within its card at ${width}px`);
      }
    }
  }
  const terminalStages = layout.groups.find((group) => group.id === "contract-split").stages;
  const split = terminalStages.find(stage => stage.id === "split"), contract = terminalStages.find(stage => stage.id === "agreements");
  assert.ok(Math.abs(contract.left - split.left) <= 1 && Math.abs(contract.right - split.right) <= 1, `contract entry and splitting must share a column at ${width}px`);
  assert.ok(contract.bottom <= split.top - 1, `contract entry must sit above splitting without overlap at ${width}px`);
  const fulfillment = layout.groups.find((group) => group.id === "fulfillment").stages;
  for (const [index, stage] of fulfillment.entries()) {
    const first = fulfillment[0];
    assert.ok(Math.abs(stage.left - first.left) <= 1 && Math.abs(stage.right - first.right) <= 1, `${stage.id} must share the vertical parallel-branch column at ${width}px`);
    if (index > 0) {
      assert.ok(stage.top >= fulfillment[index - 1].bottom - 1, `${stage.id} must follow the previous parallel branch without overlap at ${width}px`);
    }
  }
  const raisedIds = ["design", "procurement", "production"];
  const singleNodes = layout.groups.filter((group) => group.stages.length === 1 && !raisedIds.includes(group.id)).map((group) => group.stages[0]);
  const centerY = ({ top, bottom }) => (top + bottom) / 2;
  const baseline = centerY(singleNodes[0]);
  for (const stage of singleNodes) {
    assert.ok(Math.abs(centerY(stage) - baseline) <= 1.5, `${stage.id} must align its card center with the horizontal flow line at ${width}px`);
  }
  assert.ok(Math.abs(centerY(split) - baseline) <= 1.5, `${width}px splitting must stay on the main flow centerline`);
  const raisedStages = layout.groups.filter(group => raisedIds.includes(group.id)).flatMap(group => group.stages);
  const procurement = raisedStages.find(stage => stage.id === "procurement");
  const design = raisedStages.find(stage => stage.id === "design");
  const productionCenter = centerY(procurement), designCenter = centerY(design);
  assert.ok(productionCenter < baseline - 1.5, `${width}px procurement and production must be above the main centerline`);
  assert.ok(designCenter < productionCenter - 1.5, `${width}px design must be above the procurement centerline`);
  assert.ok(Math.abs(centerY(raisedStages.find(stage => stage.id === "production")) - productionCenter) <= 1.5, `${width}px procurement and production must follow the same upper line`);
  const contractSplit = layout.groups.find(group => group.id === "contract-split");
  assert.deepEqual(contractSplit.connectors.map(connector => connector.kind), ['incoming', 'review-contract'], 'independent contract entry must have no fork/join or right outgoing arm');
  assert.ok(['none', 'normal'].includes(layout.contractRightArm), 'independent contract entry must have no right outgoing pseudo-element');
  const review = layout.groups.find(group => group.id === "entry").stages[0];
  const reviewContract = layout.reviewContract;
  assert.ok(reviewContract && reviewContract.points.length > 1, 'the review-to-contract terminal branch must expose its visible path');
  assert.equal(reviewContract.decorative, 'true');
  assert.equal(reviewContract.pointerEvents, 'none');
  const reviewBranchStart = reviewContract.points[0], reviewBranchEnd = reviewContract.points.at(-1);
  assert.ok(Math.abs(reviewBranchStart.x - review.right) <= 1.5 && Math.abs(reviewBranchStart.y - centerY(review)) <= 1.5, `${width}px contract entry must branch directly from order review`);
  assert.ok(Math.abs(reviewBranchEnd.x - contract.left) <= 1.5 && Math.abs(reviewBranchEnd.y - centerY(contract)) <= 1.5, `${width}px contract branch must terminate at contract entry's left center`);
  for (const group of layout.groups.filter((item) => item.id === 'fulfillment')) {
    const branchCenter = (group.stages[0].top + group.stages.at(-1).bottom) / 2;
    assert.ok(Math.abs(branchCenter - baseline) <= 1.5, `${group.id} branches must fan out and rejoin around the shared flow centerline at ${width}px`);
    const fork = group.connectors.find((connector) => connector.kind === "fork");
    const join = group.connectors.find((connector) => connector.kind === "join");
    assert.ok(fork && join, `${group.id} must expose both fork and join lines at ${width}px`);
    for (const line of [fork, join]) {
      assert.equal(line.decorative, "true", "flow lines must remain decorative and not compete with accessible stage controls");
      assert.ok(Math.abs(line.top - centerY(group.stages[0])) <= 1.5, `${group.id} ${line.kind} must begin at the first branch card center at ${width}px`);
      assert.ok(Math.abs(line.bottom - centerY(group.stages.at(-1))) <= 1.5, `${group.id} ${line.kind} must end at the last branch card center at ${width}px`);
    }
    assert.ok(Math.abs(fork.left - group.left) <= 1.5, `${group.id} must fork at its incoming edge at ${width}px`);
    assert.ok(Math.abs(join.right - group.right) <= 1.5, `${group.id} must rejoin at its outgoing edge at ${width}px`);
  }
  for (const [index, group] of layout.groups.entries()) {
    const incoming = group.connectors.filter((connector) => connector.kind === "incoming");
    assert.equal(incoming.length, index === 0 ? 0 : 1, `${group.id} must have exactly the expected incoming flow line`);
    if (index === 0) continue;
    const line = incoming[0];
    assert.equal(line.decorative, "true");
    assert.ok(Math.abs(line.left - layout.groups[index - 1].right) <= 1.5, `${group.id} incoming line must start at the previous group edge at ${width}px`);
    assert.ok(Math.abs(line.right - group.left) <= 1.5, `${group.id} incoming line must finish at its group edge at ${width}px`);
    const expectedStartY = group.id === "procurement" ? designCenter : ["production", "shipping"].includes(group.id) ? productionCenter : baseline;
    const expectedEndY = group.id === "design" ? designCenter : ["procurement", "production"].includes(group.id) ? productionCenter : baseline;
    if (["design", "procurement", "shipping"].includes(group.id)) {
      assert.ok(line.points.length > 1, `${group.id} must provide a visible stepped connector`);
      const start = line.points[0], end = line.points.at(-1);
      assert.ok(Math.abs(start.x - line.left) <= 1.5 && Math.abs(start.y - expectedStartY) <= 1.5, `${width}px ${group.id} connector must start at the preceding card center`);
      assert.ok(Math.abs(end.x - line.right) <= 1.5 && Math.abs(end.y - expectedEndY) <= 1.5, `${width}px ${group.id} connector must end at the next card center`);
    } else {
      assert.ok(Math.abs(line.top - expectedStartY) <= 1.5 && Math.abs(line.top - expectedEndY) <= 1.5, `${group.id} incoming line must follow its card centerline at ${width}px`);
    }
  }
  const stock = layout.stockShipping;
  assert.ok(stock && stock.points.length > 1, "the stock-to-shipping branch must provide a visible connector path");
  assert.equal(stock.decorative, true, "the stock-to-shipping branch must remain decorative");
  assert.equal(stock.pointerEvents, "none", "the stock-to-shipping branch must not intercept card clicks");
  assert.equal(stock.focusable, false, "the stock-to-shipping branch must not add keyboard stops");
  const start = stock.points[0], end = stock.points.at(-1);
  const shipping = layout.groups.find(group => group.id === "shipping");
  const shippingIncoming = shipping.connectors.find(connector => connector.kind === "incoming");
  const shippingEntranceX = (shippingIncoming.left + shippingIncoming.right) / 2;
  const designIncoming = layout.groups.find(group => group.id === "design").connectors.find(connector => connector.kind === "incoming");
  const splitExitX = (designIncoming.left + designIncoming.right) / 2;
  assert.ok(layout.stockOrigin, 'the stock route must expose its split-side horizontal origin');
  assert.ok(Math.abs(layout.stockOrigin.left - split.right) <= 1.5 && Math.abs(layout.stockOrigin.top - baseline) <= 1.5, `${width}px stock branch must begin at the split card's right center`);
  assert.ok(Math.abs(layout.stockOrigin.right - start.x) <= 1.5 && Math.abs(start.y - baseline) <= 1.5, `${width}px stock origin must connect to the vertical bypass inside the column gap`);
  assert.ok(Math.abs(start.x - splitExitX) <= 1.5, `${width}px upper production and lower stock routes must share the split-side fork`);
  assert.ok(start.x > contract.right + 1, 'stock bypass must clear the terminal contract card right edge');
  assert.ok(Math.abs(end.x - shippingEntranceX) <= 2 && Math.abs(end.y - baseline) <= 2, `${width}px stock branch must join the shipping incoming line`);
  const stockCenter = Math.max(...stock.points.map(point => point.y));
  assert.ok(stockCenter > baseline + 1.5, `${width}px stock branch must pass below the main centerline`);
  assert.ok(Math.abs((baseline - productionCenter) - (stockCenter - baseline)) <= 1.5, `${width}px production and stock lanes must have equal offsets above and below the main centerline`);
  assert.ok(stockCenter > Math.max(...raisedStages.map(stage => stage.bottom)) + 4, `${width}px stock branch must pass below design, procurement and production`);
  const procurementIncoming = layout.groups.find(group => group.id === "procurement").connectors.find(connector => connector.kind === "incoming");
  const directProcurement = layout.splitProcurement;
  assert.ok(directProcurement && directProcurement.points.length > 1 && directProcurement.end, `${width}px splitting must expose a direct route to procurement`);
  assert.equal(directProcurement.decorative, true, "the direct procurement route must remain decorative");
  assert.equal(directProcurement.pointerEvents, "none", "the direct procurement route must not intercept card clicks");
  assert.equal(directProcurement.focusable, false, "the direct procurement route must not add keyboard stops");
  const directStart = directProcurement.points[0], directTurn = directProcurement.points.at(-1);
  const bypassCenter = directStart.y;
  assert.ok(Math.abs(directStart.x - splitExitX) <= 1.5 && bypassCenter > productionCenter + 1.5 && bypassCenter < baseline - 1.5, `${width}px direct procurement must branch from the shared split-side vertical line below the procurement centerline`);
  assert.ok(Math.abs((productionCenter - designCenter) - (bypassCenter - productionCenter)) <= 1.5, `${width}px design and its bypass must have equal offsets above and below the procurement centerline`);
  assert.ok(Math.abs(directTurn.x - directProcurement.end.left) <= 1.5 && Math.abs(directTurn.y - productionCenter) <= 1.5, `${width}px direct procurement must reach its shared upper incoming segment`);
  assert.ok(Math.abs(directProcurement.end.right - procurement.left) <= 1.5 && Math.abs(directProcurement.end.top - centerY(procurement)) <= 1.5, `${width}px direct procurement must end at the procurement card's left center`);
  assert.ok(Math.abs(directTurn.x - (procurementIncoming.left + procurementIncoming.right) / 2) <= 1.5, `${width}px direct procurement must rise within the design-to-procurement gap`);
  const beneathDesign = directProcurement.points.filter(point => point.x >= design.left && point.x <= design.right);
  assert.ok(beneathDesign.length > 1 && beneathDesign.every(point => Math.abs(point.y - bypassCenter) <= 1.5 && point.y > design.bottom + 1), `${width}px direct procurement must bypass the design card along its lower parallel line`);
  const connectorRoutes = [
    { label: "stock", points: stock.points },
    { label: "review-to-contract", points: reviewContract.points },
    { label: "split-to-design", points: designIncoming.points },
    { label: "design-to-procurement", points: procurementIncoming.points },
    { label: "production-to-shipping", points: shippingIncoming.points },
    { label: "split-to-procurement", points: [...directProcurement.points, { x: directProcurement.end.right, y: directProcurement.end.top }] },
  ];
  for (const group of layout.groups) for (const stage of group.stages) {
    for (const route of connectorRoutes) assert.equal(route.points.some(point => point.x > stage.left + 1 && point.x < stage.right - 1 && point.y > stage.top + 1 && point.y < stage.bottom - 1), false, `${width}px ${route.label} route must not cross the ${stage.id} card`);
  }
}

async function assertDraftNavigationProtection(page, drawer, stageTabs) {
  await stageTab(stageTabs, "订单确认").click();
  await drawer.locator('[data-ai-action="sales-order.review.save"]').waitFor();
  const contractNumber = drawer.getByRole("textbox", { name: "发货日期", exact: true });
  await contractNumber.waitFor();
  const originalNumber = await contractNumber.inputValue();
  const draftNumber = `${originalNumber || "HT"}-UNSAVED`;
  await contractNumber.fill(draftNumber);
  for (const stage of stages) {
    const tab = stageTab(stageTabs, stage.label);
    assert.equal(await tab.isDisabled(), true, `${stage.label} must not discard an active order draft`);
    assert.equal(await tab.getAttribute("aria-disabled"), "true", `${stage.label} must announce its disabled draft state`);
  }
  const workflow = drawer.getByRole("region", { name: "订单业务状态", exact: true });
  assert.equal(await workflow.locator('[data-workflow-stage="archive"]').getByRole("button").isDisabled(), true, "archiving must remain disabled while editing an order");
  for (const key of ["application", "shipping"]) {
    const card = stageTabs.locator(`[data-workflow-stage="${key}"]`);
    for (const corner of ["top-left", "top-right", "bottom-left", "bottom-right"]) {
      await clickCardPoint(page, card, corner);
      await assertSelectedStage(stageTabs, "订单确认", `${key} ${corner} must not bypass disabled editing navigation`);
      assert.equal(detailViewFromUrl(page.url()), "", "disabled card clicks must not change the stage URL");
      assert.equal(await contractNumber.inputValue(), draftNumber, "disabled card clicks must preserve the edited fulfillment text");
    }
  }
  await resetWorkflowScroll(drawer);
  await assertSelectedStage(stageTabs, "订单确认", "editing must preserve the order entry selection");
  assert.equal(detailViewFromUrl(page.url()), "", "editing must preserve the default entry URL");
  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  const discard = page.getByRole("dialog", { name: "是否放弃修改", exact: true });
  await discard.waitFor();
  await discard.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discard.waitFor({ state: "detached" });
  assert.equal(await contractNumber.inputValue(), draftNumber, "declining discard must preserve the edited contract number");
  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await discard.getByRole("button", { name: "确认放弃", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await page.getByRole("row", { name: `打开订单 ${smokeData.crmContract.name} 详情`, exact: true }).click();
  await drawer.locator('[data-ai-action="sales-order.review.save"]').waitFor();
  for (const stage of stages) {
    assert.equal(await stageTab(stageTabs, stage.label).isDisabled(), false, `${stage.label} should become available after explicit draft discard`);
  }
}

async function assertWorkflowStageStatus(tablist, key, label, status, state) {
  const stage = tablist.locator(`[data-workflow-stage="${key}"]`);
  const tab = stage.getByRole("tab", { name: label, exact: true });
  const statusBadge = stage.locator(".contract-workflow__status");
  await statusBadge.waitFor();
  const actualStatus = (await statusBadge.textContent()).trim();
  const stageText = (await stage.textContent()).replace(/\s+/g, " ").trim();
  assert.equal(actualStatus, status, `${label} must show ${status}; rendered stage: ${stageText}`);
  assert.equal(await tab.getAttribute("data-workflow-state"), state, `${label} must expose its ${state} business state`);
  assert.equal(await tab.getAttribute("aria-describedby"), `order-workflow-${key}-status`, `${label} must associate its accessible status description with the tab`);
}

async function captureStageScreenshot(drawer, stage) {
  if (!stageScreenshotDir) return;
  await drawer.screenshot({ path: `${stageScreenshotDir}/${stage}.png` });
}

async function assertDockedTopTabs(stageBody, tablist, label) {
  await tablist.waitFor();
  const tabBand = stageBody.locator('[data-ai-component="sales-order-detail-secondary-tabs"]');
  assert.equal(await tabBand.count(), 1, `${label}详情必须具有唯一的固定二级页签栏`);
  await tabBand.waitFor();
  assert.equal(
    await tablist.evaluate((tabs) => tabs.closest('[data-ai-component="sales-order-detail-secondary-tabs"]') !== null),
    true,
    `${label}页签必须位于固定导航带内`,
  );

  const layout = await stageBody.evaluate((body) => {
    const tabs = body.querySelector('[data-ai-component="sales-order-detail-secondary-tabs"]');
    const bodyBox = body.getBoundingClientRect();
    const tabBox = tabs?.getBoundingClientRect();
    return {
      bodyTop: bodyBox.top,
      bodyLeft: bodyBox.left + body.clientLeft,
      bodyRight: bodyBox.left + body.clientLeft + body.clientWidth,
      tabTop: tabBox?.top ?? null,
      tabLeft: tabBox?.left ?? null,
      tabRight: tabBox?.right ?? null,
      scrollTop: body.scrollTop,
    };
  });
  assert.equal(layout.scrollTop, 0, `${label}详情切换后正文必须保持在顶部`);
  assert.notEqual(layout.tabTop, null, `${label}详情正文和页签都必须具有可见布局`);
  assertDockedTabGeometry(layout, label, "初始状态");

  const scrolledLayout = await stageBody.evaluate(async (body) => {
    const tabs = body.querySelector('[data-ai-component="sales-order-detail-secondary-tabs"]');
    const spacerHost = tabs?.parentElement || body;
    const spacer = document.createElement("div");
    spacer.dataset.orderStageStickyTestSpacer = "";
    spacer.style.height = `${Math.max(body.clientHeight + 600, 1000)}px`;
    spacer.style.minHeight = spacer.style.height;
    spacer.style.pointerEvents = "none";
    spacerHost.appendChild(spacer);
    body.scrollTop = Math.min(320, body.scrollHeight - body.clientHeight);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));

    const bodyBox = body.getBoundingClientRect();
    const tabBox = tabs?.getBoundingClientRect();
    const result = {
      bodyTop: bodyBox.top,
      bodyLeft: bodyBox.left + body.clientLeft,
      bodyRight: bodyBox.left + body.clientLeft + body.clientWidth,
      tabTop: tabBox?.top ?? null,
      tabLeft: tabBox?.left ?? null,
      tabRight: tabBox?.right ?? null,
      scrollTop: body.scrollTop,
    };

    body.scrollTop = 0;
    spacer.remove();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return result;
  });
  assert.ok(scrolledLayout.scrollTop >= 200, `${label}吸顶回归必须产生真实正文滚动`);
  assertDockedTabGeometry(scrolledLayout, label, "滚动后");
}

function assertDockedTabGeometry(layout, label, state) {
  assert.notEqual(layout.tabTop, null, `${label}${state}页签栏必须可见`);
  assert.ok(
    Math.abs(layout.tabTop - layout.bodyTop) <= 1.5,
    `${label}${state}页签必须紧贴订单业务状态栏，当前顶部间距为 ${Math.abs(layout.tabTop - layout.bodyTop)}px`,
  );
  assert.ok(
    Math.abs(layout.tabLeft - layout.bodyLeft) <= 1.5,
    `${label}${state}页签左侧必须铺满正文滚动区，当前空隙为 ${Math.abs(layout.tabLeft - layout.bodyLeft)}px`,
  );
  assert.ok(
    Math.abs(layout.tabRight - layout.bodyRight) <= 1.5,
    `${label}${state}页签右侧必须铺满正文滚动区，当前空隙为 ${Math.abs(layout.tabRight - layout.bodyRight)}px`,
  );
}

async function assertFinanceStageTabs(page, stageBody, tablist, { kind, labels }) {
  const keys = ["pending", "completed", "ledger"];
  const panelId = `order-${kind}-view-panel`;
  const tabs = keys.map((key, index) => ({
    key,
    label: labels[index],
    locator: tablist.getByRole("tab", { name: labels[index], exact: true }),
  }));
  const panel = stageBody.locator(`#${panelId}`);

  await panel.waitFor();
  assert.equal(await panel.getAttribute("role"), "tabpanel", `${kind} should expose its active view as a tab panel`);
  assert.equal(await tablist.getAttribute("aria-orientation"), "horizontal", `${labels[0]}所在页签组应声明为横向`);
  assert.deepEqual(
    await tablist.getByRole("tab").evaluateAll((elements) => elements.map((element) => element.getAttribute("aria-label"))),
    labels,
    `${kind} should expose exactly the requested finance views in order`,
  );
  assert.equal(await tablist.getByRole("tab").count(), 3, `${kind} should expose exactly three finance tabs`);

  for (const tab of tabs) {
    const countId = `order-${kind}-view-count-${tab.key}`;
    assert.equal(await tab.locator.getAttribute("id"), `order-${kind}-view-tab-${tab.key}`, `${tab.label} should have a stable id`);
    assert.equal(await tab.locator.getAttribute("aria-controls"), panelId, `${tab.label} should control the shared finance panel`);
    assert.equal(await tab.locator.getAttribute("aria-describedby"), countId, `${tab.label} should reference its readable count`);
    assert.equal(await stageBody.locator(`#${countId}`).count(), 1, `${tab.label} should expose exactly one count description`);
    assert.equal(
      await tab.locator.getAttribute("data-ai-action"),
      `orders.ledger.${kind}.view.${tab.key}`,
      `${tab.label} should expose a stable domain action`,
    );
  }
  await assertFinanceTabSelection(tablist, panel, tabs, "pending", `${labels[0]} should be selected by default`);

  await installFocusPreventScrollProbe(page);
  const keyboardCases = [
    { key: "ArrowRight", expected: "completed" },
    { key: "ArrowDown", expected: "ledger" },
    { key: "ArrowLeft", expected: "completed" },
    { key: "ArrowUp", expected: "pending" },
    { key: "End", expected: "ledger" },
    { key: "Home", expected: "pending" },
  ];

  const spacerToken = `${kind}-finance-tab-scroll-probe`;
  const baselineScroll = await createStageScrollProbe(page, stageBody, spacerToken);
  try {
    for (const keyboardCase of keyboardCases) {
      const currentKey = await awaitSelectedTabKey(tablist);
      const current = tabs.find((tab) => tab.key === currentKey);
      assert.ok(current, `${kind} should have a selected finance tab before ${keyboardCase.key}`);
      await current.locator.evaluate((element) => element.focus({ preventScroll: true }));
      await clearFocusPreventScrollProbe(page);
      await current.locator.press(keyboardCase.key);

      const expected = tabs.find((tab) => tab.key === keyboardCase.expected);
      await assertFinanceTabSelection(
        tablist,
        panel,
        tabs,
        keyboardCase.expected,
        `${keyboardCase.key} should select ${expected.label}`,
      );
      assert.equal(
        await expected.locator.evaluate((element) => document.activeElement === element),
        true,
        `${keyboardCase.key} should focus ${expected.label}`,
      );
      await assertFocusUsedPreventScroll(page, `order-${kind}-view-tab-${keyboardCase.expected}`, keyboardCase.key);
      assert.deepEqual(
        await readScrollPosition(page, stageBody),
        baselineScroll,
        `${keyboardCase.key} should not move the ${kind} stage body or document scroll`,
      );
    }
  } finally {
    await removeStageScrollProbe(stageBody, spacerToken);
  }
}

async function assertFinanceTabSelection(tablist, panel, tabs, selectedKey, message) {
  const selected = tabs.find((tab) => tab.key === selectedKey);
  await selected.locator.evaluate(async (element) => {
    for (let attempt = 0; attempt < 20 && element.getAttribute("aria-selected") !== "true"; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.equal(await selected.locator.getAttribute("aria-selected"), "true", message);
  assert.equal(await selected.locator.getAttribute("tabindex"), "0", `${selected.label} should be the roving tab stop`);
  assert.equal(await tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, "exactly one finance tab should be selected");
  assert.equal(await tablist.locator('[role="tab"][tabindex="0"]').count(), 1, "exactly one finance tab should be tabbable");
  assert.equal(await panel.getAttribute("aria-labelledby"), await selected.locator.getAttribute("id"), "finance panel should reference its selected tab");
  for (const tab of tabs.filter((item) => item.key !== selectedKey)) {
    assert.equal(await tab.locator.getAttribute("aria-selected"), "false", `${tab.label} should not be selected`);
    assert.equal(await tab.locator.getAttribute("tabindex"), "-1", `${tab.label} should leave the tab sequence`);
  }
}

async function awaitSelectedTabKey(tablist) {
  const selectedId = await tablist.locator('[role="tab"][aria-selected="true"]').getAttribute("id");
  return String(selectedId || "").split("-").at(-1);
}

async function installFocusPreventScrollProbe(page) {
  await page.evaluate(() => {
    if (!window.__orderDetailFocusProbeInstalled) {
      const nativeFocus = HTMLElement.prototype.focus;
      window.__orderDetailFocusProbeInstalled = true;
      window.__orderDetailFocusProbeCalls = [];
      HTMLElement.prototype.focus = function focus(options) {
        window.__orderDetailFocusProbeCalls.push({
          id: this.id || "",
          preventScroll: options?.preventScroll === true,
        });
        return nativeFocus.call(this, options);
      };
    }
    window.__orderDetailFocusProbeCalls = [];
  });
}

async function clearFocusPreventScrollProbe(page) {
  await page.evaluate(() => { window.__orderDetailFocusProbeCalls = []; });
}

async function assertFocusUsedPreventScroll(page, expectedId, key) {
  const calls = await page.evaluate(() => window.__orderDetailFocusProbeCalls || []);
  assert.equal(
    calls.some((call) => call.id === expectedId && call.preventScroll === true),
    true,
    `${key} should focus ${expectedId} with preventScroll`,
  );
}

async function createStageScrollProbe(page, stageBody, token) {
  await stageBody.evaluate(async (body, spacerToken) => {
    body.querySelector(`[data-order-finance-tab-scroll-probe="${spacerToken}"]`)?.remove();
    const spacer = document.createElement("div");
    spacer.dataset.orderFinanceTabScrollProbe = spacerToken;
    spacer.style.height = `${Math.max(body.clientHeight + 600, 1000)}px`;
    spacer.style.minHeight = spacer.style.height;
    spacer.style.pointerEvents = "none";
    spacer.setAttribute("aria-hidden", "true");
    body.appendChild(spacer);
    body.scrollTop = Math.min(240, body.scrollHeight - body.clientHeight);
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  }, token);
  const baseline = await readScrollPosition(page, stageBody);
  assert.ok(baseline.stageBody >= 160, "finance tab scroll regression should create real stage-body scrolling");
  return baseline;
}

async function removeStageScrollProbe(stageBody, token) {
  await stageBody.evaluate(async (body, spacerToken) => {
    body.querySelector(`[data-order-finance-tab-scroll-probe="${spacerToken}"]`)?.remove();
    body.scrollTop = 0;
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  }, token);
}

async function readScrollPosition(page, stageBody) {
  return page.evaluate((body) => ({
    stageBody: body.scrollTop,
    window: window.scrollY,
    documentElement: document.documentElement.scrollTop,
    documentBody: document.body.scrollTop,
  }), await stageBody.elementHandle());
}

async function assertPlainStageInset(stageBody, label) {
  assert.equal(await stageBody.getByRole("tablist").count(), 0, `${label}阶段不应出现空的二级页签栏`);
  const layout = await stageBody.evaluate((body) => {
    const firstVisibleChild = [...body.children].find((element) => {
      const box = element.getBoundingClientRect();
      return getComputedStyle(element).display !== "none" && box.width > 0 && box.height > 0;
    });
    const bodyBox = body.getBoundingClientRect();
    const childBox = firstVisibleChild?.getBoundingClientRect();
    return {
      bodyTop: bodyBox.top,
      childTop: childBox?.top ?? null,
      paddingTop: Number.parseFloat(getComputedStyle(body).paddingTop),
      scrollTop: body.scrollTop,
    };
  });
  assert.equal(layout.scrollTop, 0, `${label}详情切换后正文必须保持在顶部`);
  assert.ok(Math.abs(layout.paddingTop - 24) <= 1.5, `${label}正文必须保留 24px 顶部内边距`);
  assert.notEqual(layout.childTop, null, `${label}正文必须具有可见内容`);
  assert.ok(
    Math.abs(layout.childTop - layout.bodyTop - layout.paddingTop) <= 1.5,
    `${label}正文内容必须遵循顶部内边距`,
  );
}

async function assertSplitWorkspaceTabs(page, drawer) {
  const tablist = drawer.getByRole("tablist", { name: "拆单视图", exact: true });
  const contractTab = tablist.getByRole("tab", { name: "合同产品", exact: true });
  const resultTab = tablist.getByRole("tab", { name: "拆单结果", exact: true });
  const contractPanel = drawer.locator('[data-ai-split-workspace-panel="contract-products"]');
  const resultPanel = drawer.locator('[data-ai-split-workspace-panel="split-results"]');
  await tablist.waitFor();

  assert.equal(await tablist.getAttribute("aria-orientation"), "horizontal");
  assert.equal(await tablist.getByRole("tab").count(), 2, "the split workspace must expose exactly two tabs");
  await assertTabPanelRelationship(contractTab, contractPanel, "contract products");
  await assertTabPanelRelationship(resultTab, resultPanel, "split results");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "contract-products");
  assert.equal(await drawer.getByRole("table", { name: "合同产品", exact: true }).count(), 1, "contract products must be visible by default");
  assert.equal(await drawer.getByRole("table", { name: "拆单结果", exact: true }).count(), 0, "split results must be hidden by default");

  await contractTab.focus();
  await page.keyboard.press("ArrowRight");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "split-results");
  assert.equal(await resultTab.evaluate((element) => document.activeElement === element), true, "ArrowRight must focus split results");
  assert.equal(await drawer.getByRole("table", { name: "拆单结果", exact: true }).count(), 1, "split results must become visible after keyboard selection");
  assert.equal(await drawer.getByRole("table", { name: "合同产品", exact: true }).count(), 0, "contract products must be hidden on the result tab");

  await page.keyboard.press("Home");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "contract-products");
  assert.equal(await contractTab.evaluate((element) => document.activeElement === element), true, "Home must focus contract products");
  await page.keyboard.press("End");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "split-results");
  assert.equal(await resultTab.evaluate((element) => document.activeElement === element), true, "End must focus split results");
  await page.keyboard.press("ArrowLeft");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "contract-products");
  assert.equal(await contractTab.evaluate((element) => document.activeElement === element), true, "ArrowLeft must focus contract products");
}

async function assertTabPanelRelationship(tab, panel, label) {
  const [tabId, panelId] = await Promise.all([tab.getAttribute("id"), panel.getAttribute("id")]);
  assert.ok(tabId, `${label} tab must have an id`);
  assert.ok(panelId, `${label} panel must have an id`);
  assert.equal(await tab.getAttribute("aria-controls"), panelId, `${label} tab must control its panel`);
  assert.equal(await panel.getAttribute("aria-labelledby"), tabId, `${label} panel must be labelled by its tab`);
}

async function assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, selectedKey) {
  const contractSelected = selectedKey === "contract-products";
  await (contractSelected ? contractPanel : resultPanel).waitFor();
  await (contractSelected ? resultPanel : contractPanel).waitFor({ state: "hidden" });
  assert.equal(await contractTab.getAttribute("aria-selected"), String(contractSelected));
  assert.equal(await resultTab.getAttribute("aria-selected"), String(!contractSelected));
  assert.equal(await contractTab.getAttribute("tabindex"), contractSelected ? "0" : "-1");
  assert.equal(await resultTab.getAttribute("tabindex"), contractSelected ? "-1" : "0");
  assert.equal(await tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, "exactly one split workspace tab must be selected");
}

async function assertStage(drawer, tablist, page, stage) {
  await assertSelectedStage(tablist, stage.label, `${stage.label} should be selected`);
  await assertCurrentStage(drawer, stage.label);
  assert.equal(detailViewFromUrl(await page.url()), stage.id === "contract" ? "" : stage.id, `${stage.label} should be represented in the URL`);
  if (stage.heading) await drawer.getByRole("heading", { name: stage.heading, exact: true }).first().waitFor();
  if (stage.empty) await drawer.getByText(stage.empty, { exact: true }).waitFor();
  if (stage.id === "application") {
    assert.equal(await drawer.locator('[data-sales-order-detail-footer]').count(), 0, "saved application views must not reserve a footer");
    for (const name of ["编辑", "进入订单确认"]) assert.equal(await drawer.getByRole("button", { name, exact: true }).count(), 0);
  }
}

async function assertSelectedStage(tablist, label, message) {
  const tab = stageTab(tablist, label);
  await tab.waitFor();
  await tab.evaluate(async (element) => {
    for (let attempt = 0; attempt < 20 && element.getAttribute("aria-selected") !== "true"; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.equal(await tab.getAttribute("aria-selected"), "true", message);
  assert.equal(await tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, "exactly one stage should be selected");
}

async function assertCurrentStage(drawer, label) {
  await assertSelectedStage(drawer.getByRole("tablist", { name: "订单业务入口", exact: true }), label);
  assert.equal(await drawer.getByText(/^当前查看：/).count(), 0, "the redundant current-view label must stay removed");
}

function detailViewFromUrl(value) {
  return new URL(value).searchParams.get("orders-detail-view") || "";
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
