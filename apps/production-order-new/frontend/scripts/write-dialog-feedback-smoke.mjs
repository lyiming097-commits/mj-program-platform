import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_ORDER,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

const componentFiles = [
  "ProductEditDialog.vue",
  "ProductSplitDialog.vue",
  "StageExecutionDialog.vue",
  "StagePlanDialog.vue",
  "ArchiveDialog.vue",
];

for (const name of componentFiles) {
  const source = await readFile(new URL(`../src/components/orders/${name}`, import.meta.url), "utf8");
  assert.match(source, /const operationBusy = computed\(/, `${name} must combine parent and local busy state`);
  assert.match(source, /if \(operationBusy\.value\) return;/, `${name} must synchronously reject duplicate actions`);
  assert.match(source, /@close="requestClose"/, `${name} must route modal close through requestClose`);
  assert.match(source, /role="alert"/, `${name} must expose API failures inside the dialog`);
}
for (const name of ["TaskCenterPage.vue", "BonusPage.vue"]) {
  const source = await readFile(new URL(`../src/pages/${name}`, import.meta.url), "utf8");
  assert.match(source, /useUnsavedChangesGuard\(/, `${name} must register dirty drafts with the app guard`);
  assert.match(source, /DraftBaseline/, `${name} must compare edits with an opening baseline`);
}

let urgePosts = 0;
let settlementPosts = 0;
let paymentPosts = 0;

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  await page.route("**/api/production-order-new/urge-tasks**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() !== "POST" || url.pathname !== "/api/production-order-new/urge-tasks") {
      return route.fallback();
    }
    urgePosts += 1;
    await delay(180);
    return fail(route, "催办接口故障");
  });

  await page.route("**/api/production-order-new/bonuses**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "GET" && url.pathname === "/api/production-order-new/bonuses") {
      const row = {
        orderNo: SMOKE_ORDER.orderNo,
        title: SMOKE_ORDER.title,
        customer: SMOKE_ORDER.customer,
        sales: "自动化验收用户",
        completedAt: "2099-01-01T10:00:00+08:00",
        stage: "done",
        status: "done",
        statusLabel: "已归档，可结算",
        amount: 240,
        salesAmount: 240,
        costAmount: 100,
        ownFactoryAmount: 0,
        expenseAmount: 20,
        salesBonus: 2,
        ownProductBonus: 0,
        netProfitBonus: 5,
        totalBonus: 7,
      };
      return json(route, {
        ok: true,
        summary: {
          eligibleOrders: [row],
          allOrders: [row],
          unreachedOrders: [],
          expenseEntries: [],
          rates: { salesRate: 1, ownRate: 1, profitRate: 5 },
        },
        history: [{
          settlementNo: "SMOKE-SETTLEMENT-001",
          sales: "自动化验收用户",
          periodStart: "2099-01-01",
          periodEnd: "2099-01-31",
          items: [{ ...row, id: "SMOKE-BONUS-ROW-001" }],
          totalBonus: 7,
          reviewer: "自动化审核人",
          settledAt: "2099-02-01T10:00:00+08:00",
          paidAt: "",
          paymentReference: "",
          status: "settled",
          statusLabel: "已结算",
          rateSnapshot: { salesRate: 1, ownRate: 1, profitRate: 5 },
        }],
      });
    }
    if (request.method() === "POST" && url.pathname === "/api/production-order-new/bonuses") {
      settlementPosts += 1;
      await delay(180);
      return fail(route, "提成结算接口故障");
    }
    return route.fallback();
  });
  await page.route("**/api/production-order-new/bonuses/*/pay", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    paymentPosts += 1;
    await delay(180);
    return fail(route, "提成发放接口故障");
  });

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (reason) => problems.push(`pageerror: ${reason.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  await page.goto(`${baseUrl}#/tasks`, { waitUntil: "load" });
  await waitUntilReady(page);

  await page.locator('[data-ai-action="tasks.urge.open"]').click();
  let dialog = page.getByRole("dialog", { name: "发起节点催办", exact: true });
  await dialog.waitFor();
  await formControl(dialog, "关联订单", "select").selectOption({ index: 1 });
  await dialog.getByText("正在读取订单节点…", { exact: true }).waitFor({ state: "detached" });
  await formControl(dialog, "接收人", "select").selectOption({ index: 1 });
  await formControl(dialog, "催办内容", "textarea").fill("专项回归催办内容");

  await page.waitForTimeout(50);
  await page.getByRole("button", { name: /^提成管理(?:$|\s)/ }).dispatchEvent("click");
  let discard = page.getByRole("alertdialog", { name: "是否离开当前操作", exact: true });
  await discard.waitFor();
  assert.equal(await page.evaluate(() => window.location.hash), "#/tasks", "dirty task form must keep its workspace URL");
  await discard.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await formControl(dialog, "催办内容", "textarea").inputValue(), "专项回归催办内容");

  const urgeSubmit = dialog.locator('[data-ai-action="tasks.urge.submit"]');
  await urgeSubmit.evaluate((button) => {
    button.click();
    button.click();
  });
  await page.waitForFunction(() => document.querySelector('[data-ai-action="tasks.urge.submit"]')?.disabled);
  assert.equal(await dialog.getByRole("button", { name: "取消", exact: true }).isDisabled(), true);
  await dialog.getByRole("alert").filter({ hasText: "催办接口故障" }).waitFor();
  assert.equal(urgePosts, 1, "rapid task submission must issue one request");
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  discard = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discard.getByRole("button", { name: "确认放弃", exact: true }).click();
  await dialog.waitFor({ state: "detached" });

  await page.getByRole("button", { name: /^提成管理(?:$|\s)/ }).click();
  await page.waitForFunction(() => window.location.hash === "#/bonus");
  await page.getByLabel("业务员筛选", { exact: true }).selectOption("自动化验收用户");
  await page.locator('[data-ai-action="bonus.order.select"]').first().click();
  await page.locator('[data-ai-action="bonus.settlement.open"]').click();
  dialog = page.getByRole("dialog", { name: "确认正式结算", exact: true });
  await formControl(dialog, "审核人", "input").fill("专项审核人");
  await formControl(dialog, "结算说明", "textarea").fill("专项结算说明");

  await page.waitForTimeout(50);
  await page.getByRole("button", { name: /^任务系统(?:$|\s)/ }).dispatchEvent("click");
  discard = page.getByRole("alertdialog", { name: "是否离开当前操作", exact: true });
  await discard.waitFor();
  assert.equal(await page.evaluate(() => window.location.hash), "#/bonus", "dirty settlement form must keep its workspace URL");
  await discard.getByRole("button", { name: "继续编辑", exact: true }).click();

  const settlementSubmit = dialog.locator('[data-ai-action="bonus.settlement.submit"]');
  await settlementSubmit.evaluate((button) => {
    button.click();
    button.click();
  });
  await page.waitForFunction(() => document.querySelector('[data-ai-action="bonus.settlement.submit"]')?.disabled);
  assert.equal(await dialog.getByRole("button", { name: "取消", exact: true }).isDisabled(), true);
  await dialog.getByRole("alert").filter({ hasText: "提成结算接口故障" }).waitFor();
  assert.equal(settlementPosts, 1, "rapid settlement submission must issue one request");
  await dialog.getByRole("button", { name: "取消", exact: true }).click();
  await page.getByRole("alertdialog", { name: "是否放弃修改", exact: true }).getByRole("button", { name: "确认放弃", exact: true }).click();
  await dialog.waitFor({ state: "detached" });

  await page.getByRole("tab", { name: /历史结算/ }).click();
  await page.locator('[data-ai-action="bonus.payment.open"]').click();
  dialog = page.getByRole("dialog", { name: "登记提成发放", exact: true });
  await formControl(dialog, "付款凭证或流水号", "input").fill("SMOKE-PAY-REFERENCE");
  await formControl(dialog, "发放说明", "textarea").fill("专项发放说明");
  const paymentSubmit = dialog.locator('[data-ai-action="bonus.payment.submit"]');
  await paymentSubmit.evaluate((button) => {
    button.click();
    button.click();
  });
  await page.waitForFunction(() => document.querySelector('[data-ai-action="bonus.payment.submit"]')?.disabled);
  assert.equal(await dialog.getByRole("button", { name: "取消", exact: true }).isDisabled(), true);
  await dialog.getByRole("alert").filter({ hasText: "提成发放接口故障" }).waitFor();
  assert.equal(paymentPosts, 1, "rapid payment submission must issue one request");

  const unexpectedProblems = problems.filter((problem) => !problem.includes("server responded with a status of 500"));
  assert.equal(problems.length, 3, "each intentional API failure should remain observable to the browser");
  assert.deepEqual(unexpectedProblems, []);
  console.log(JSON.stringify({
    ok: true,
    guardedNavigationForms: 2,
    inlineApiErrors: 3,
    duplicateRequestGuards: { urgePosts, settlementPosts, paymentPosts },
    guardedOrderDialogs: componentFiles.length,
  }));
} finally {
  await browser.close();
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();
}

function formControl(dialog, label, selector) {
  return dialog.locator("label").filter({ hasText: label }).locator(selector).first();
}

function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}

function json(route, body, status = 200) {
  return route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

function fail(route, message) {
  return json(route, { ok: false, error: message }, 500);
}
