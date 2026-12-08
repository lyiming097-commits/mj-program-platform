import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_ORDER,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl =
  process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotDir =
  process.env.DESKTOP_SHELL_SCREENSHOT_DIR ||
  ".codex-artifacts/desktop-audit/global";
const viewport = { width: 1440, height: 900 };
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function auditOrder(index) {
  const suffix = String(index + 1).padStart(3, "0");
  return {
    ...clone(SMOKE_ORDER),
    orderNo: `AUDIT-ORDER-${suffix}`,
    title: `桌面交互审计订单 ${suffix}`,
    projectName: `桌面交互审计项目 ${suffix}`,
    customer: `桌面审计客户 ${suffix}`,
    customerName: `桌面审计客户 ${suffix}`,
  };
}

const auditOrders = Array.from({ length: 32 }, (_, index) => auditOrder(index));
const auditOrderByNo = new Map(
  auditOrders.map((order) => [order.orderNo, order]),
);
const feeOwnerOptions = [
  "客户承担",
  "我方承担",
  "费用暂不确定",
  "双方均摊",
  "物流方承担",
  "项目预算承担",
  "售后预算承担",
  "销售预算承担",
  "生产预算承担",
  "安装预算承担",
  "客户后付",
  "其他约定",
];

function roundedBox(box) {
  return Object.fromEntries(
    Object.entries(box).map(([key, value]) => [key, Math.round(value)]),
  );
}

async function elementBox(locator) {
  return locator.evaluate((element) => {
    const box = element.getBoundingClientRect();
    return {
      top: box.top,
      right: box.right,
      bottom: box.bottom,
      left: box.left,
      width: box.width,
      height: box.height,
    };
  });
}

async function waitForAnimations(locator) {
  await locator.evaluate(async (element) => {
    await Promise.all(
      element
        .getAnimations()
        .map((animation) => animation.finished.catch(() => undefined)),
    );
  });
}

function scrollSnapshot(page, drawerBody = null, menu = null) {
  return page.evaluate(
    ({ bodySelector, menuSelector }) => {
      const body = bodySelector ? document.querySelector(bodySelector) : null;
      const menu = menuSelector ? document.querySelector(menuSelector) : null;
      return {
        windowY: window.scrollY,
        htmlTop: document.documentElement.scrollTop,
        bodyTop: document.body.scrollTop,
        drawerTop: body?.scrollTop ?? null,
        menuTop: menu?.scrollTop ?? null,
      };
    },
    {
      bodySelector: drawerBody,
      menuSelector: menu,
    },
  );
}

async function clippedControls(scope, selector) {
  return scope.locator(selector).evaluateAll((elements) =>
    elements
      .filter((element) => {
        const style = getComputedStyle(element);
        const box = element.getBoundingClientRect();
        return (
          style.display !== "none" &&
          style.visibility !== "hidden" &&
          box.width > 0 &&
          box.height > 0
        );
      })
      .filter(
        (element) =>
          element.scrollWidth > element.clientWidth + 1 ||
          element.scrollHeight > element.clientHeight + 1,
      )
      .map((element) => ({
        text:
          element.getAttribute("aria-label") ||
          element.getAttribute("title") ||
          element.textContent?.trim() ||
          element.tagName,
        clientWidth: element.clientWidth,
        scrollWidth: element.scrollWidth,
        clientHeight: element.clientHeight,
        scrollHeight: element.scrollHeight,
      })),
  );
}

async function assertKeyboardFocusVisible(locator, message) {
  await locator.focus();
  const state = await locator.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      active: document.activeElement === element,
      focusVisible: element.matches(":focus-visible"),
      outlineStyle: style.outlineStyle,
      outlineWidth: style.outlineWidth,
    };
  });
  assert.equal(state.active, true, `${message}: control must receive focus`);
  assert.equal(
    state.focusVisible,
    true,
    `${message}: control must match :focus-visible`,
  );
  assert.notEqual(
    state.outlineStyle,
    "none",
    `${message}: outline must remain visible`,
  );
  assert.ok(
    parseFloat(state.outlineWidth) >= 2,
    `${message}: outline must be at least 2px`,
  );
}

try {
  await mkdir(screenshotDir, { recursive: true });
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  const problems = [];

  await installProductionOrderMocks(page);
  await installPlatformApiMocks(page);

  await page.route(
    (url) => url.pathname.includes("/api/production-order-new/orders"),
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      if (request.method() !== "GET") return route.fallback();
      if (url.pathname === "/api/production-order-new/orders") {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            ok: true,
            items: clone(auditOrders),
            total: auditOrders.length,
            page: 1,
            pageSize: 100,
          }),
        });
      }
      const orderNo = decodeURIComponent(url.pathname.split("/").at(-1));
      const order = auditOrderByNo.get(orderNo);
      if (!order) return route.fallback();
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ok: true,
          item: {
            ...clone(order),
            products: clone(SMOKE_ORDER.products),
            records: [],
            expenses: [],
          },
        }),
      });
    },
  );

  await page.route(
    (url) => url.pathname === "/api/production-order-new/business-settings",
    async (route) => {
      if (route.request().method() !== "GET") return route.fallback();
      const items = [
        ...clone(smokeData.businessSettings),
        { key: "contract_fee_owners", value: feeOwnerOptions },
      ];
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ok: true,
          items,
          values: Object.fromEntries(
            items.map((item) => [item.key, item.value]),
          ),
        }),
      });
    },
  );

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) {
      problems.push(`console: ${message.text()}`);
    }
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) =>
    problems.push(`requestfailed: ${request.method()} ${request.url()}`),
  );

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page
    .locator(".app-state[role='status']")
    .waitFor({ state: "detached" });
  await page
    .getByRole("tabpanel", { name: "生产订单列表", exact: true })
    .waitFor({ timeout: 10000 }).catch(async (error) => {
      throw new Error(`订单列表未出现：${(await page.locator("body").innerText()).slice(0, 700)}；${problems.join("；")}`, { cause: error });
    });

  const sidebar = page.locator(".platform-sidebar.is-fixed");
  const tabsHost = page.locator("#production-order-tabs-host");
  const moduleContent = page.locator(".module-content");
  const orderTable = page.locator(".order-table-wrap");
  const addButton = page.locator("[data-ai-action='orders.create']");
  const orderNavigation = sidebar.getByRole("button", {
    name: /^订单管理(?:$|\s)/,
  });
  const listTab = page
    .getByRole("tablist", { name: "订单数据视图", exact: true })
    .getByRole("tab", { name: "订单列表", exact: true });

  const shell = {
    sidebar: roundedBox(await elementBox(sidebar)),
    tabsHost: roundedBox(await elementBox(tabsHost)),
    moduleContent: roundedBox(await elementBox(moduleContent)),
  };
  assert.deepEqual(shell.sidebar, {
    top: 0,
    right: 216,
    bottom: 900,
    left: 0,
    width: 216,
    height: 900,
  });
  assert.equal(
    shell.tabsHost.top,
    0,
    "top tabs must start at the viewport top",
  );
  assert.equal(
    shell.tabsHost.left,
    shell.sidebar.right,
    "top tabs must start after the fixed sidebar",
  );
  assert.equal(
    shell.tabsHost.right,
    viewport.width,
    "top tabs must remain inside the viewport",
  );
  assert.equal(
    shell.moduleContent.left,
    shell.sidebar.right,
    "page content must clear the fixed sidebar",
  );
  assert.equal(
    shell.moduleContent.bottom,
    viewport.height,
    "page content must end at the viewport edge",
  );

  const documentWidths = await page.evaluate(() => ({
    htmlClient: document.documentElement.clientWidth,
    htmlScroll: document.documentElement.scrollWidth,
    bodyClient: document.body.clientWidth,
    bodyScroll: document.body.scrollWidth,
    windowY: window.scrollY,
  }));
  assert.equal(
    documentWidths.htmlScroll,
    documentWidths.htmlClient,
    "document must not overflow horizontally",
  );
  assert.equal(
    documentWidths.bodyScroll,
    documentWidths.bodyClient,
    "body must not overflow horizontally",
  );
  assert.equal(
    documentWidths.windowY,
    0,
    "desktop shell must not use outer-page scrolling",
  );

  assert.deepEqual(
    await clippedControls(
      page,
      ".platform-sidebar button, #production-order-tabs-host button, .orders-page .list-toolbar button",
    ),
    [],
    "shell, navigation, tabs, and toolbar controls must not clip text",
  );

  // Establish keyboard modality before checking the three persistent chrome regions.
  await page.keyboard.press("Tab");
  await assertKeyboardFocusVisible(orderNavigation, "sidebar navigation");
  await assertKeyboardFocusVisible(listTab, "top workspace tab");
  await assertKeyboardFocusVisible(addButton, "primary toolbar action");

  const beforeTabClick = {
    windowY: await page.evaluate(() => window.scrollY),
    moduleTop: await moduleContent.evaluate((element) => element.scrollTop),
    sidebar: roundedBox(await elementBox(sidebar)),
    tabsHost: roundedBox(await elementBox(tabsHost)),
    addButton: roundedBox(await elementBox(addButton)),
  };
  const contractTab = page
    .getByRole("tablist", { name: "订单执行阶段", exact: true })
    .getByRole("tab", { name: "合同中", exact: true });
  await contractTab.click();
  await page.waitForFunction(
    () =>
      document
        .querySelector("[data-tab-scope='orders-stage'] [aria-selected='true']")
        ?.getAttribute("aria-label") === "合同中",
  );
  assert.equal(
    await page.evaluate(() => window.scrollY),
    beforeTabClick.windowY,
  );
  assert.equal(
    await moduleContent.evaluate((element) => element.scrollTop),
    beforeTabClick.moduleTop,
  );
  assert.deepEqual(
    roundedBox(await elementBox(sidebar)),
    beforeTabClick.sidebar,
  );
  assert.deepEqual(
    roundedBox(await elementBox(tabsHost)),
    beforeTabClick.tabsHost,
  );
  assert.deepEqual(
    roundedBox(await elementBox(addButton)),
    beforeTabClick.addButton,
  );
  assert.equal(
    await contractTab.evaluate((element) => document.activeElement === element),
    true,
    "clicked stage tab must retain focus",
  );

  await page.screenshot({
    path: `${screenshotDir}/orders-list-1440x900.png`,
    fullPage: false,
  });

  const tableRange = await orderTable.evaluate((element) => ({
    clientWidth: element.clientWidth,
    scrollWidth: element.scrollWidth,
    clientHeight: element.clientHeight,
    scrollHeight: element.scrollHeight,
  }));
  assert.ok(
    tableRange.scrollWidth > tableRange.clientWidth,
    "wide order fields must scroll inside the table viewport",
  );
  assert.ok(
    tableRange.scrollHeight > tableRange.clientHeight,
    "long order lists must scroll inside the table viewport",
  );

  const auditRow = page.locator("[data-ai-action='orders.open']").nth(10);
  await auditRow.focus();
  const tableBeforeDrawer = await orderTable.evaluate((element) => ({
    top: element.scrollTop,
    left: element.scrollLeft,
  }));
  assert.ok(
    tableBeforeDrawer.top > 0,
    "focusing a lower row must establish a non-zero table scroll position",
  );
  await auditRow.press("Enter");
  const detailDrawer = page.locator(".order-detail-drawer");
  await detailDrawer.waitFor();
  await waitForAnimations(detailDrawer);
  const detailBox = roundedBox(await elementBox(detailDrawer));
  assert.deepEqual(detailBox, {
    top: 0,
    right: 1440,
    bottom: 900,
    left: 360,
    width: 1080,
    height: 900,
  });
  assert.deepEqual(
    await page.evaluate(() => [
      document.documentElement.style.overflow,
      document.body.style.overflow,
      window.scrollY,
    ]),
    ["hidden", "hidden", 0],
    "detail drawer must lock the page without moving it",
  );
  assert.deepEqual(
    await orderTable.evaluate((element) => ({
      top: element.scrollTop,
      left: element.scrollLeft,
    })),
    tableBeforeDrawer,
    "opening detail must retain the underlying table position",
  );
  assert.deepEqual(
    await clippedControls(
      detailDrawer,
      ".detail-header button, [role='tablist'] button, .detail-footer button",
    ),
    [],
    "detail header, stage tabs, and footer actions must not clip text",
  );
  await page.screenshot({
    path: `${screenshotDir}/order-detail-1440x900.png`,
    fullPage: false,
  });

  const detailContent = detailDrawer.locator("#order-detail-content");
  await detailContent.evaluate((element) => {
    element.scrollTop = Math.min(
      420,
      element.scrollHeight - element.clientHeight,
    );
  });
  const outerBeforeDetailStage = await scrollSnapshot(page);
  await detailDrawer.getByRole("tab", { name: "费用", exact: true }).click();
  await detailContent.locator("[data-ai-stage-panel='expense']").waitFor();
  assert.deepEqual(
    await scrollSnapshot(page),
    outerBeforeDetailStage,
    "detail stage changes must not scroll the document",
  );
  assert.equal(
    await detailContent.evaluate((element) => element.scrollTop),
    0,
    "a newly selected detail stage must start at its own top",
  );

  await detailDrawer.getByTitle("关闭详情", { exact: true }).click();
  await detailDrawer.waitFor({ state: "detached" });
  assert.deepEqual(
    await orderTable.evaluate((element) => ({
      top: element.scrollTop,
      left: element.scrollLeft,
    })),
    tableBeforeDrawer,
    "closing detail must return to the same table position",
  );
  assert.equal(
    await auditRow.evaluate((element) => document.activeElement === element),
    true,
    "closing detail must return focus to the opened row",
  );

  const tableBeforeCreate = await orderTable.evaluate((element) => ({
    top: element.scrollTop,
    left: element.scrollLeft,
  }));
  await addButton.click();
  const createDrawer = page.getByRole("dialog", {
    name: "创建生产订单",
    exact: true,
  });
  await createDrawer.waitFor();
  const createPanel = createDrawer.locator(".create-order-drawer");
  await waitForAnimations(createPanel);
  const createBody = createDrawer.locator(".create-order-drawer-body");
  const createFooter = createDrawer.locator(".create-order-drawer-footer");
  assert.deepEqual(roundedBox(await elementBox(createPanel)), detailBox);
  const footerBox = roundedBox(await elementBox(createFooter));
  assert.equal(
    footerBox.bottom,
    viewport.height,
    "create footer must stay at the viewport bottom",
  );
  assert.ok(footerBox.top >= 0, "create footer must remain visible");
  assert.deepEqual(
    await page.evaluate(() => [
      document.documentElement.style.overflow,
      document.body.style.overflow,
      window.scrollY,
    ]),
    ["hidden", "hidden", 0],
  );
  assert.deepEqual(
    await orderTable.evaluate((element) => ({
      top: element.scrollTop,
      left: element.scrollLeft,
    })),
    tableBeforeCreate,
    "opening create must retain the underlying table position",
  );
  const createBodyWidths = await createBody.evaluate((element) => ({
    client: element.clientWidth,
    scroll: element.scrollWidth,
  }));
  assert.equal(
    createBodyWidths.scroll,
    createBodyWidths.client,
    "create body must not leak horizontal overflow",
  );
  assert.deepEqual(
    await clippedControls(
      createDrawer,
      ".create-order-drawer-header button, .contract-stage-header, .create-order-drawer-footer button",
    ),
    [],
    "create header, stage controls, and footer actions must not clip text",
  );
  await page.screenshot({
    path: `${screenshotDir}/order-create-1440x900.png`,
    fullPage: false,
  });

  // Reproduce the risky path explicitly: a lower OrderFormSelect opens above
  // the field, End moves to the last option, and only the teleported menu may
  // scroll. The drawer body and document must stay exactly where the user left them.
  const bottomFeeOwner = createDrawer.getByRole("combobox", {
    name: "第 5 行费用承担方",
    exact: true,
  });
  await bottomFeeOwner.evaluate((element) =>
    element.scrollIntoView({ block: "end", behavior: "instant" }),
  );
  await page.waitForTimeout(50);
  const selectAnchorBefore = roundedBox(await elementBox(bottomFeeOwner));
  const scrollBeforeOpen = await scrollSnapshot(
    page,
    ".create-order-drawer-body",
  );
  await bottomFeeOwner.click();
  const selectMenu = page.getByRole("listbox", {
    name: "第 5 行费用承担方",
    exact: true,
  });
  await selectMenu.waitFor();
  const menuBox = roundedBox(await elementBox(selectMenu));
  assert.ok(
    menuBox.top >= 8 && menuBox.bottom <= viewport.height - 8,
    "select menu must remain inside the viewport",
  );
  assert.deepEqual(
    await scrollSnapshot(page, ".create-order-drawer-body"),
    scrollBeforeOpen,
    "opening a lower select must not move the drawer or document",
  );

  await bottomFeeOwner.press("End");
  await page.waitForFunction((label) => {
    const combo = document.querySelector(
      `[role='combobox'][aria-label="${label}"]`,
    );
    const activeId = combo?.getAttribute("aria-activedescendant");
    return (
      activeId &&
      document.getElementById(activeId)?.textContent?.trim() === "其他约定"
    );
  }, "第 5 行费用承担方");
  const scrollAfterEnd = await scrollSnapshot(
    page,
    ".create-order-drawer-body",
    ".app-detail-select-menu[aria-label='第 5 行费用承担方']",
  );
  assert.equal(scrollAfterEnd.windowY, scrollBeforeOpen.windowY);
  assert.equal(scrollAfterEnd.htmlTop, scrollBeforeOpen.htmlTop);
  assert.equal(scrollAfterEnd.bodyTop, scrollBeforeOpen.bodyTop);
  assert.equal(scrollAfterEnd.drawerTop, scrollBeforeOpen.drawerTop);
  assert.ok(
    scrollAfterEnd.menuTop > 0,
    "End must scroll only the options menu to its last item",
  );
  assert.deepEqual(
    roundedBox(await elementBox(bottomFeeOwner)),
    selectAnchorBefore,
    "keyboard option navigation must not move the select field",
  );

  await bottomFeeOwner.press("ArrowUp");
  await bottomFeeOwner.press("ArrowDown");
  const scrollAfterArrows = await scrollSnapshot(
    page,
    ".create-order-drawer-body",
    ".app-detail-select-menu[aria-label='第 5 行费用承担方']",
  );
  assert.equal(scrollAfterArrows.windowY, scrollBeforeOpen.windowY);
  assert.equal(scrollAfterArrows.htmlTop, scrollBeforeOpen.htmlTop);
  assert.equal(scrollAfterArrows.bodyTop, scrollBeforeOpen.bodyTop);
  assert.equal(scrollAfterArrows.drawerTop, scrollBeforeOpen.drawerTop);
  await bottomFeeOwner.press("Escape");
  await selectMenu.waitFor({ state: "detached" });

  await createDrawer.getByRole("button", { name: "关闭", exact: true }).click();
  await createDrawer.waitFor({ state: "detached" });
  assert.deepEqual(
    await orderTable.evaluate((element) => ({
      top: element.scrollTop,
      left: element.scrollLeft,
    })),
    tableBeforeCreate,
    "closing create must return to the same table position",
  );
  assert.equal(
    await addButton.evaluate((element) => document.activeElement === element),
    true,
    "closing create must restore focus to the add button",
  );
  assert.deepEqual(
    await page.evaluate(() => [
      document.documentElement.style.overflow,
      document.body.style.overflow,
      window.scrollY,
    ]),
    ["", "", 0],
    "closing the final drawer must restore document styles without moving it",
  );

  assert.deepEqual(problems, []);
  console.log(
    JSON.stringify({
      ok: true,
      viewport,
      shell,
      documentWidths,
      tableRange,
      detailBox,
      footerBox,
      orderFormSelect: {
        anchor: selectAnchorBefore,
        menu: menuBox,
        drawerTop: scrollAfterEnd.drawerTop,
        menuTopAfterEnd: scrollAfterEnd.menuTop,
        windowY: scrollAfterEnd.windowY,
      },
      screenshots: [
        "orders-list-1440x900.png",
        "order-detail-1440x900.png",
        "order-create-1440x900.png",
      ],
    }),
  );
} finally {
  await browser.close();
}
