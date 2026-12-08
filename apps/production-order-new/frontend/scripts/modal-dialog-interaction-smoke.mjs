import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });

let releaseCreate;
const createGate = new Promise((resolve) => { releaseCreate = resolve; });

function scrollLockState(page) {
  return page.evaluate(() => ({
    htmlOverflow: document.documentElement.style.overflow,
    bodyOverflow: document.body.style.overflow,
    htmlOverscroll: document.documentElement.style.overscrollBehavior,
    bodyOverscroll: document.body.style.overscrollBehavior,
    bodyPaddingRight: document.body.style.paddingRight,
    scrollY: window.scrollY,
  }));
}

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  await installProductionOrderMocks(page);
  await installPlatformApiMocks(page);
  await page.route((url) => (
    url.pathname === "/api/production-order-new/urge-tasks"
  ), async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await createGate;
    return route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({ ok: true, created: true, item: { ticketNo: "SMOKE-URGE-CREATED" } }),
    });
  });
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(`${baseUrl}#/tasks`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });

  const originalLock = await scrollLockState(page);
  const opener = page.locator('[data-ai-action="tasks.urge.open"]');
  await opener.waitFor();
  await opener.click();

  let dialog = page.getByRole("dialog", { name: "发起节点催办", exact: true });
  await dialog.waitFor();
  let locked = await scrollLockState(page);
  assert.equal(locked.htmlOverflow, "hidden", "task dialog must lock document scrolling");
  assert.equal(locked.bodyOverflow, "hidden", "task dialog must lock body scrolling");

  await fillTaskDraft(dialog);
  await dialog.getByRole("button", { name: "关闭", exact: true }).click();
  let confirm = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await confirm.waitFor();
  locked = await scrollLockState(page);
  assert.equal(locked.htmlOverflow, "hidden", "nested modal must keep the document lock");
  assert.equal(locked.bodyOverflow, "hidden", "nested modal must keep the body lock");

  await confirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  await confirm.waitFor({ state: "detached" });
  locked = await scrollLockState(page);
  assert.equal(locked.htmlOverflow, "hidden", "closing a nested modal must not unlock its parent");
  assert.equal(locked.bodyOverflow, "hidden", "closing a nested modal must not unlock its parent body lock");
  await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label") === "关闭");

  await dialog.getByRole("button", { name: "关闭", exact: true }).click();
  confirm = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await confirm.getByRole("button", { name: "确认放弃", exact: true }).click();
  await dialog.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-action") === "tasks.urge.open");
  assert.deepEqual(await scrollLockState(page), originalLock, "closing the last dialog must restore document scroll styles and position");

  await opener.click();
  dialog = page.getByRole("dialog", { name: "发起节点催办", exact: true });
  await dialog.waitFor();
  await fillTaskDraft(dialog);
  await dialog.locator('[data-ai-action="tasks.urge.submit"]').click();
  await dialog.waitFor({ state: "visible" });
  await page.waitForFunction(() => document.querySelector(".modal-dialog")?.getAttribute("aria-busy") === "true");

  const busyClose = dialog.getByRole("button", { name: "处理中，请稍候", exact: true });
  assert.equal(await busyClose.isDisabled(), true, "busy modal close button must be disabled");
  await page.keyboard.press("Escape");
  assert.equal(await dialog.count(), 1, "Escape must not close a busy modal");
  const backdrop = page.locator(".modal-backdrop").last();
  await backdrop.click({ position: { x: 8, y: 8 } });
  assert.equal(await dialog.count(), 1, "backdrop click must not close a busy modal");

  releaseCreate();
  await dialog.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.documentElement.style.overflow !== "hidden" && document.body.style.overflow !== "hidden");
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({ ok: true, nestedScrollLock: true, focusRestore: true, busyCloseGuard: true }));
} finally {
  releaseCreate?.();
  await browser.close();
}

async function fillTaskDraft(dialog) {
  await dialog.locator("label").filter({ hasText: "关联订单" }).locator("select").selectOption({ index: 1 });
  await dialog.getByText("正在读取订单节点…", { exact: true }).waitFor({ state: "detached" });
  await dialog.locator("label").filter({ hasText: "接收人" }).locator("select").selectOption({ index: 1 });
  await dialog.locator("label").filter({ hasText: "催办内容" }).locator("textarea").fill("弹窗交互专项回归");
}
