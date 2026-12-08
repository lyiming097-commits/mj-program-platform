import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_CUSTOMER,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl =
  process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });

const firstTaskNo = "SMOKE-WORKSHOP-001";
const secondTaskNo = "SMOKE-WORKSHOP-002";
const firstProjectName = "自动化车间项目一";
const secondProjectName = "自动化车间项目二";

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function taskFixture(taskNo, projectName) {
  return {
    ...clone(smokeData.workshopTask),
    taskNo,
    orderNo: `SMOKE-ORDER-${taskNo.at(-1)}`,
    productNo: `SMOKE-PRODUCT-${taskNo.at(-1)}`,
    productName: "自动化产品",
    processName: "自动化产品·钣金",
    status: "queued",
    statusLabel: "待排产",
    canOperate: true,
    productionTaskSheet: {
      customerName: SMOKE_CUSTOMER.name,
      crmCustomerId: SMOKE_CUSTOMER.id,
      crmCustomerSnapshot: { source: "crm", ...SMOKE_CUSTOMER },
      contract: "",
      taskDate: "2099-01-01",
      projectName,
      sales: "自动化验收用户",
      createdBy: "自动化验收用户",
      orderType: "外部订单",
      warrantyPeriod: "一年",
      packagingMethod: "标准包装",
      products: [
        {
          productCode: "MJ-SMOKE-001",
          makeBuy: "自制",
          productName: "自动化产品",
          specification: "SMOKE-01",
          unit: "件",
          quantity: "2",
          dueDate: "2099-12-31",
          customized: "否",
          shippingMethod: "物流发货",
          labelContent: "",
          brandModel: "迈杰 SMOKE-01",
          customContent: "",
        },
      ],
    },
  };
}

function documentScrollState(page) {
  return page.evaluate(() => ({
    htmlOverflow: document.documentElement.style.overflow,
    bodyOverflow: document.body.style.overflow,
    htmlOverscroll: document.documentElement.style.overscrollBehavior,
    bodyOverscroll: document.body.style.overscrollBehavior,
    bodyPaddingRight: document.body.style.paddingRight,
  }));
}

function pageLocation(page) {
  return page.evaluate(
    () =>
      `${window.location.pathname}${window.location.search}${window.location.hash}`,
  );
}

function taskDrawer(page) {
  return page.locator("aside.production-task-drawer");
}

function discardDialog(page) {
  return page.getByRole("alertdialog", {
    name: "是否放弃修改",
    exact: true,
  });
}

async function openTaskDrawer(page, taskNo = firstTaskNo) {
  const row = page.locator(`[data-task-no="${taskNo}"]`);
  await row.waitFor();
  await row.focus();
  await row.press("Enter");
  const drawer = taskDrawer(page);
  await drawer.waitFor();
  return { drawer, row };
}

async function makeTaskDirty(page, value) {
  const drawer = taskDrawer(page);
  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  const projectName = drawer.getByLabel("项目名称", { exact: true });
  await projectName.fill(value);
  return { drawer, projectName };
}

async function confirmDiscard(page) {
  const confirm = discardDialog(page);
  await confirm.waitFor();
  await confirm.getByRole("button", { name: "确认放弃", exact: true }).click();
  await confirm.waitFor({ state: "detached" });
}

async function triggerUrlContext(page, taskNo) {
  return page.evaluate((nextTaskNo) => {
    const url = new URL(window.location.href);
    url.searchParams.set("workshop-task", nextTaskNo);
    const target = `${url.pathname}${url.search}${url.hash}`;
    window.history.pushState(window.history.state, "", target);
    window.dispatchEvent(new PopStateEvent("popstate"));
    return target;
  }, taskNo);
}

let taskRows = [
  taskFixture(firstTaskNo, firstProjectName),
  taskFixture(secondTaskNo, secondProjectName),
];
let failNextTaskSave = false;
let failNextReservation = false;
let saveGate = null;
let releaseSaveGate = null;

try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
  });
  const problems = [];
  await installProductionOrderMocks(page);
  await installPlatformApiMocks(page);

  await page.route(
    (url) => url.pathname.includes("/workshop-tasks"),
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const method = request.method();
      const path = url.pathname;

      if (
        path === "/api/production-order-new/workshop-tasks" &&
        method === "GET"
      ) {
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            ok: true,
            items: clone(taskRows),
            total: taskRows.length,
          }),
        });
      }

      const saveMatch = path.match(
        /^\/api\/production-order-new\/workshop-tasks\/([^/]+)\/save_sheet$/,
      );
      if (saveMatch && method === "POST") {
        if (saveGate) {
          await saveGate;
          saveGate = null;
          releaseSaveGate = null;
        }
        if (failNextTaskSave) {
          failNextTaskSave = false;
          return route.fulfill({
            status: 500,
            contentType: "application/json",
            body: JSON.stringify({ ok: false, error: "任务单保存接口失败" }),
          });
        }
        const taskNo = decodeURIComponent(saveMatch[1]);
        const payload = request.postDataJSON() || {};
        const index = taskRows.findIndex((item) => item.taskNo === taskNo);
        const nextTask = {
          ...taskRows[index],
          productionTaskSheet: clone(payload.productionTaskSheet || {}),
        };
        taskRows.splice(index, 1, nextTask);
        return route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({ ok: true, item: clone(nextTask) }),
        });
      }

      const reservationMatch = path.match(
        /^\/api\/production-order-new\/workshop-tasks\/([^/]+)\/reservations$/,
      );
      if (reservationMatch && method === "POST" && failNextReservation) {
        failNextReservation = false;
        return route.fulfill({
          status: 500,
          contentType: "application/json",
          body: JSON.stringify({ ok: false, error: "资源预约接口失败" }),
        });
      }

      return route.fallback();
    },
  );

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) {
      problems.push(`console: ${message.text()}`);
    }
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) =>
    problems.push(`requestfailed: ${request.url()}`),
  );

  await page.goto(`${baseUrl}#/workshop`, { waitUntil: "load" });
  await page
    .locator(".app-state[role='status']")
    .waitFor({ state: "detached" });
  await page
    .getByRole("heading", { name: "生产任务单", exact: true })
    .waitFor();

  const originalScroll = await documentScrollState(page);

  // Escape opens the same discard surface and cancelling restores the draft field.
  let { drawer, row } = await openTaskDrawer(page);
  let scroll = await documentScrollState(page);
  assert.equal(
    scroll.htmlOverflow,
    "hidden",
    "task drawer must lock document scrolling",
  );
  assert.equal(
    scroll.bodyOverflow,
    "hidden",
    "task drawer must lock body scrolling",
  );
  let dirty = await makeTaskDirty(page, "继续编辑时保留的车间草稿");
  await dirty.projectName.focus();
  await page.keyboard.press("Escape");
  let confirm = discardDialog(page);
  await confirm.waitFor();
  assert.equal(
    await dirty.projectName.inputValue(),
    "继续编辑时保留的车间草稿",
  );
  await confirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  await confirm.waitFor({ state: "detached" });
  assert.equal(
    await dirty.projectName.inputValue(),
    "继续编辑时保留的车间草稿",
  );
  assert.equal(
    await dirty.projectName.evaluate(
      (element) => document.activeElement === element,
    ),
    true,
    "continuing must restore focus to the draft field",
  );

  // Header X asks before discarding, then returns focus to the row opener.
  await drawer.locator("[data-ai-action='workshop.task.close']").click();
  await confirmDiscard(page);
  await drawer.waitFor({ state: "detached" });
  assert.equal(
    await row.evaluate((element) => document.activeElement === element),
    true,
    "discarding must restore focus to the task row",
  );
  assert.deepEqual(
    await documentScrollState(page),
    originalScroll,
    "closing the drawer must restore document scroll styles",
  );

  // Backdrop, Escape, and footer close all share the same dirty-state guard.
  ({ drawer } = await openTaskDrawer(page));
  await makeTaskDirty(page, "遮罩关闭保护草稿");
  await page.locator(".production-task-drawer-backdrop").click({
    position: { x: 8, y: 8 },
  });
  await discardDialog(page).waitFor();
  await confirmDiscard(page);
  await drawer.waitFor({ state: "detached" });

  ({ drawer } = await openTaskDrawer(page));
  dirty = await makeTaskDirty(page, "Esc 关闭保护草稿");
  await dirty.projectName.focus();
  await page.keyboard.press("Escape");
  await discardDialog(page).waitFor();
  await confirmDiscard(page);
  await drawer.waitFor({ state: "detached" });

  ({ drawer } = await openTaskDrawer(page));
  await makeTaskDirty(page, "底部关闭保护草稿");
  await drawer.getByRole("button", { name: "关闭", exact: true }).click();
  await discardDialog(page).waitFor();
  await confirmDiscard(page);
  await drawer.waitFor({ state: "detached" });

  // Same-page URL context changes preserve the old URL on cancel and apply the
  // requested task only after explicit discard confirmation.
  ({ drawer } = await openTaskDrawer(page));
  dirty = await makeTaskDirty(page, "URL 上下文切换保护草稿");
  const previousUrl = await pageLocation(page);
  const targetUrl = await triggerUrlContext(page, secondTaskNo);
  confirm = discardDialog(page);
  await confirm.waitFor();
  assert.equal(await pageLocation(page), previousUrl);
  assert.equal(await dirty.projectName.inputValue(), "URL 上下文切换保护草稿");
  await confirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  await confirm.waitFor({ state: "detached" });
  assert.equal(await pageLocation(page), previousUrl);

  assert.equal(await triggerUrlContext(page, secondTaskNo), targetUrl);
  confirm = discardDialog(page);
  await confirm.waitFor();
  await confirm.getByRole("button", { name: "确认放弃", exact: true }).click();
  await confirm.waitFor({ state: "detached" });
  await page
    .getByRole("dialog", { name: secondProjectName, exact: true })
    .waitFor();
  assert.equal(await pageLocation(page), targetUrl);
  scroll = await documentScrollState(page);
  assert.equal(
    scroll.htmlOverflow,
    "hidden",
    "switching drawers must retain scroll lock",
  );
  assert.equal(
    scroll.bodyOverflow,
    "hidden",
    "switching drawers must retain body lock",
  );
  await taskDrawer(page)
    .locator("[data-ai-action='workshop.task.close']")
    .click();
  await taskDrawer(page).waitFor({ state: "detached" });

  // Reset the deep-link context before testing a row-opened task again.
  await page.evaluate(() => {
    const url = new URL(window.location.href);
    url.searchParams.delete("workshop-task");
    window.history.replaceState(
      window.history.state,
      "",
      `${url.pathname}${url.search}${url.hash}`,
    );
    window.dispatchEvent(new PopStateEvent("popstate"));
  });

  // Task-save failures stay inside the active drawer as a persistent alert.
  ({ drawer } = await openTaskDrawer(page));
  await makeTaskDirty(page, "任务单接口失败草稿");
  failNextTaskSave = true;
  await drawer.getByRole("button", { name: "保存任务单", exact: true }).click();
  const taskSaveAlert = drawer.getByRole("alert");
  await taskSaveAlert.waitFor();
  assert.match(await taskSaveAlert.textContent(), /任务单保存接口失败/);
  assert.equal(
    await page.locator(".operations-page > .inline-alert.is-error").count(),
    0,
    "drawer write failures must not leak to the page-level alert",
  );
  await drawer.locator("[data-ai-action='workshop.task.close']").click();
  await confirmDiscard(page);
  await drawer.waitFor({ state: "detached" });

  // While save is pending, X, backdrop, Escape, and the footer action cannot
  // dismiss the drawer or create a discard dialog.
  ({ drawer } = await openTaskDrawer(page));
  await makeTaskDirty(page, "延迟保存中的车间任务单");
  saveGate = new Promise((resolve) => {
    releaseSaveGate = resolve;
  });
  await drawer.getByRole("button", { name: "保存任务单", exact: true }).click();
  await page.waitForFunction(
    () =>
      document
        .querySelector("aside.production-task-drawer")
        ?.getAttribute("aria-busy") === "true",
  );
  const busyClose = drawer.locator("[data-ai-action='workshop.task.close']");
  assert.equal(
    await busyClose.isDisabled(),
    true,
    "busy drawer X must be disabled",
  );
  assert.equal(
    await drawer
      .getByRole("button", { name: "关闭", exact: true })
      .isDisabled(),
    true,
    "busy drawer footer close must be disabled",
  );
  await page.locator(".production-task-drawer-backdrop").click({
    position: { x: 8, y: 8 },
  });
  await page.keyboard.press("Escape");
  assert.equal(await discardDialog(page).count(), 0);
  assert.equal(
    await drawer.count(),
    1,
    "busy close attempts must retain the drawer",
  );
  releaseSaveGate();
  await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();
  await drawer.locator("[data-ai-action='workshop.task.close']").click();
  await drawer.waitFor({ state: "detached" });

  // Reservation failures stay in the reservation dialog instead of surfacing
  // behind it on the workshop page or parent drawer.
  ({ drawer } = await openTaskDrawer(page));
  await drawer.getByRole("tab", { name: "生产流程", exact: true }).click();
  await drawer.getByRole("button", { name: "预约资源", exact: true }).click();
  const reservationDialog = page.getByRole("dialog", {
    name: "预约车间资源",
    exact: true,
  });
  await reservationDialog.waitFor();
  await reservationDialog
    .getByRole("combobox")
    .selectOption("SMOKE-RESOURCE-001");
  await reservationDialog
    .getByLabel("计划开始", { exact: true })
    .fill("2099-01-03T08:00");
  await reservationDialog
    .getByLabel("计划结束", { exact: true })
    .fill("2099-01-03T12:00");
  failNextReservation = true;
  await reservationDialog
    .getByRole("button", { name: "锁定预约", exact: true })
    .click();
  const reservationAlert = reservationDialog.getByRole("alert");
  await reservationAlert.waitFor();
  assert.match(await reservationAlert.textContent(), /资源预约接口失败/);
  assert.equal(await drawer.getByRole("alert").count(), 0);
  await reservationDialog
    .getByRole("button", { name: "取消", exact: true })
    .click();
  await reservationDialog.waitFor({ state: "detached" });
  scroll = await documentScrollState(page);
  assert.equal(
    scroll.htmlOverflow,
    "hidden",
    "closing a nested modal must retain parent lock",
  );
  assert.equal(
    scroll.bodyOverflow,
    "hidden",
    "closing a nested modal must retain parent body lock",
  );
  await drawer.locator("[data-ai-action='workshop.task.close']").click();
  await drawer.waitFor({ state: "detached" });

  assert.deepEqual(await documentScrollState(page), originalScroll);
  const unexpectedProblems = problems.filter(
    (problem) =>
      !/^console: Failed to load resource: the server responded with a status of 500 /.test(
        problem,
      ),
  );
  assert.deepEqual(unexpectedProblems, []);

  console.log(
    JSON.stringify({
      ok: true,
      closeEntrances: ["x", "backdrop", "escape", "footer"],
      draftGuard: true,
      urlContextGuard: true,
      focusRestore: true,
      scrollLock: true,
      busyCloseGuard: true,
      scopedErrors: ["task-save", "reservation"],
    }),
  );
} finally {
  releaseSaveGate?.();
  await browser.close();
}
