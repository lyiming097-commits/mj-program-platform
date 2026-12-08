const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { chromium } = require("playwright");

// Run against a local Vite server with Playwright available in NODE_PATH.
const baseUrl = (process.env.BASE_URL || "http://127.0.0.1:5188").replace(/\/$/, "");
const artifacts = process.env.ARTIFACT_DIR || fs.mkdtempSync(path.join(os.tmpdir(), "help-access-denied-"));
const title = "暂无‘我要帮助’访问权限";
const desktop = { width: 1440, height: 960 };
const mobile = { width: 390, height: 844 };
const identity = { userId: "smoke-user", sessionId: "smoke-session", name: "权限测试账号" };
const permissionFor = (permission) => ({
  ...identity,
  appPermission: permission,
  canUseApp: ["user", "admin"].includes(permission),
  canManageApp: permission === "admin",
});

async function fixture(browser, viewport, permission = "", options = {}) {
  const context = await browser.newContext({ viewport });
  const requests = [];
  let releaseSession;
  let sessionStarted;
  const sessionGate = new Promise((resolve) => { releaseSession = resolve; });
  const sessionRequest = new Promise((resolve) => { sessionStarted = resolve; });
  const session = permissionFor(permission);
  await context.addInitScript((cached) => {
    sessionStorage.setItem("mj_program_login_session", JSON.stringify(cached));
  }, options.cachedPermission ? permissionFor(options.cachedPermission) : session);
  await context.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    requests.push(url.pathname);
    const json = (body, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
    if (url.pathname === "/api/auth/session/validate") {
      if (options.authError) return json({ error: "登录已失效" }, 401);
      return json(identity);
    }
    if (url.pathname === "/api/help/session/") {
      sessionStarted();
      if (options.delaySession) await sessionGate;
      if (options.sessionError) return json({ error: "测试服务暂时不可用" }, 503);
      return json(session);
    }
    if (url.pathname.endsWith("task-summary")) {
      return json({ awaitingConfirmationCount: 0, inProgressCount: 0 });
    }
    return json({ items: [], employees: [], page: 1, total: 0, totalPages: 1 });
  });
  await context.route(`${baseUrl}/auth/**`, (route) => route.fulfill({
    contentType: "text/html", body: "<h1>Login</h1>",
  }));
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  return { context, page, requests, releaseSession, sessionRequest, errors };
}

async function assertDenied(page) {
  const heading = page.getByRole("heading", { name: title, exact: true });
  await heading.waitFor();
  assert.equal(await page.locator(".platform-sidebar").count(), 0);
  assert.equal(await page.getByRole("button", { name: "打开导航菜单" }).count(), 0);
  assert.equal(await page.getByRole("dialog").count(), 0);
  assert.equal(await page.getByRole("heading", { name: "暂无管理员权限" }).count(), 0);
  assert.equal(await page.getByRole("status").filter({ has: heading }).count(), 1);
  assert.equal(await page.getByRole("button", { name: "返回上一级", exact: true }).count(), 0);
  const card = page.getByRole("region", { name: title, exact: true });
  const layout = await card.evaluate((element) => {
    const box = element.getBoundingClientRect();
    return {
      left: box.left, right: box.right, top: box.top, bottom: box.bottom,
      center: box.left + box.width / 2, width: box.width,
      viewportWidth: innerWidth, viewportHeight: innerHeight,
      scrollWidth: document.body.scrollWidth,
      mainPadding: getComputedStyle(document.querySelector("main.app-main")).paddingLeft,
      radius: getComputedStyle(element).borderRadius,
    };
  });
  assert.equal(layout.mainPadding, "0px");
  assert.ok(layout.scrollWidth <= layout.viewportWidth);
  assert.ok(layout.left >= 16 && layout.right <= layout.viewportWidth - 16);
  assert.ok(layout.top >= 0 && layout.bottom <= layout.viewportHeight);
  assert.ok(layout.width <= 448);
  assert.ok(Math.abs(layout.center - layout.viewportWidth / 2) < 1);
  assert.equal(layout.radius, "8px");
}

async function main() {
  fs.mkdirSync(artifacts, { recursive: true });
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.CHROMIUM_EXECUTABLE_PATH } : {}),
  });
  let passed = 0;
  async function check(name, viewport, permission, run, options) {
    const state = await fixture(browser, viewport, permission, options);
    try {
      await run(state);
      assert.deepEqual(state.errors, []);
      passed += 1;
      console.log(`PASS ${name}`);
    } finally {
      state.releaseSession();
      await state.context.close();
    }
  }
  try {
    for (const [name, viewport] of [
      ["desktop", desktop], ["mobile", mobile], ["small-mobile", { width: 320, height: 568 }],
    ]) {
      await check(`denied ${name}`, viewport, "", async ({ page, requests }) => {
        await page.goto(`${baseUrl}/help/`);
        await assertDenied(page);
        assert.deepEqual(requests.filter((url) => url.startsWith("/api/help/") && url !== "/api/help/session/"), []);
        await page.screenshot({ path: path.join(artifacts, `${name}.png`), fullPage: true });
      });
    }
    for (const route of ["new/", "items/1/", "items/1/edit/", "settings/permissions/"]) {
      await check(`denied deep link ${route}`, desktop, "", async ({ page }) => {
        await page.goto(`${baseUrl}/help/${route}`);
        await assertDenied(page);
      });
    }
    for (const viewport of [desktop, mobile]) {
      await check(`no navigation flash at ${viewport.width}px`, viewport, "", async (state) => {
        await state.page.goto(`${baseUrl}/help/`);
        await state.sessionRequest;
        await state.page.getByRole("status").filter({ hasText: "正在加载..." }).waitFor();
        assert.equal(await state.page.locator(".platform-sidebar").count(), 0);
        assert.equal(await state.page.getByRole("button", { name: "打开导航菜单" }).count(), 0);
        assert.equal(await state.page.getByRole("heading", { name: title }).count(), 0);
        state.releaseSession();
        await assertDenied(state.page);
      }, { delaySession: true, cachedPermission: "admin" });
    }
    for (const permission of ["user", "admin"]) {
      await check(`authorized ${permission}`, desktop, permission, async ({ page, requests }) => {
        await page.goto(`${baseUrl}/help/`);
        await page.getByRole("button", { name: "发起求助", exact: true }).waitFor();
        assert.ok(await page.locator(".platform-sidebar").isVisible());
        assert.equal(await page.getByRole("heading", { name: title }).count(), 0);
        assert.ok(requests.includes("/api/help/items"));
      });
    }
    await check("ordinary user admin-only denial unchanged", desktop, "user", async ({ page }) => {
      await page.goto(`${baseUrl}/help/settings/permissions/`);
      await page.getByRole("heading", { name: "暂无管理员权限", exact: true }).waitFor();
      assert.ok(await page.locator(".platform-sidebar").isVisible());
      assert.equal(await page.getByRole("heading", { name: title }).count(), 0);
    });
    await check("revocation keeps mobile page accessible", mobile, "user", async ({ page }) => {
      await page.goto(`${baseUrl}/help/`);
      await page.getByRole("button", { name: "发起求助", exact: true }).waitFor();
      await page.evaluate((session) => {
        sessionStorage.setItem("mj_program_login_session", JSON.stringify(session));
        window.dispatchEvent(new CustomEvent("mj-program-login-session-change", { detail: { session } }));
      }, permissionFor(""));
      await assertDenied(page);
      assert.equal(await page.evaluate(() => document.body.classList.contains("app-mobile-menu-open")), false);
    });
    await check("session error remains retryable", desktop, "", async ({ page }) => {
      await page.goto(`${baseUrl}/help/`);
      await page.getByRole("alert").filter({ hasText: "测试服务暂时不可用" }).waitFor();
      assert.ok(await page.getByRole("button", { name: "重试", exact: true }).isVisible());
      assert.equal(await page.getByRole("heading", { name: title }).count(), 0);
    }, { sessionError: true });
    await check("expired login still redirects", desktop, "", async ({ page }) => {
      await page.goto(`${baseUrl}/help/`);
      await page.waitForURL(`${baseUrl}/auth/**`);
      assert.equal(await page.getByRole("heading", { name: title }).count(), 0);
    }, { authError: true });
    console.log(`${passed} checks passed. Screenshots: ${artifacts}`);
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
