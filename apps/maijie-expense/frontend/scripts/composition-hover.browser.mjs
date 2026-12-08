import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdir } from "node:fs/promises";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.EXPENSE_TEST_ORIGIN || "https://oa.hzmaijie.com:4433";
const assetBase = process.env.EXPENSE_TEST_ASSET_BASE;
const artifactDir = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const session = { sessionId: "composition-hover-fixture", userId: "chart-user", name: "图表验证员", canUseSystemAdmin: true, canManageApp: true };
const categories = ["办公费", "差旅费", "交通费", "餐费", "住宿费", "业务招待费", "通讯费", "自驾油费补贴"];
const date = new Date().toISOString().slice(0, 10);
const browser = await chromium.launch({ headless: true, args: ["--no-proxy-server"] });
const errors = [];

async function fixture(width, extraCategories = false) {
  const context = await browser.newContext({ viewport: { width, height: 960 } });
  await context.addInitScript(value => sessionStorage.setItem("mj_program_login_session", JSON.stringify(value)), session);
  if (assetBase) await context.route("**/maijie-expense/**", async route => {
    const url = new URL(route.request().url());
    await route.fulfill({ response: await route.fetch({ url: assetBase + url.pathname + url.search }) });
  });
  const names = extraCategories ? [...categories, ...Array.from({ length: 8 }, (_, index) => `额外费用分类${index + 1}`)] : categories;
  const claims = names.map((category, index) => ({
    id: `chart-${index}`, applicantId: session.userId, applicant: session.name, department: "验证组",
    status: "completed", date, submittedAt: `${date}T00:00:00Z`, amount: 9227 - index * 300,
    items: [{ category, amount: 9227 - index * 300 }],
  }));
  await context.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], total: 0, count: 0, unreadCount: 0 };
    if (path === "/api/auth/session/validate" || path === "/api/maijie-expense/session/") data = { ok: true, ...session };
    if (path === "/api/maijie-expense/reports/claims") data = {
      ok: true, items: claims, allowedScopes: ["personal", "department", "company"], currentDepartment: "验证组",
    };
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(`${origin}/maijie-expense/reports/`);
  await page.locator(".expense-composition-row").first().waitFor();
  return { context, page };
}

async function measure(page) {
  return page.evaluate(() => {
    const legend = document.querySelector(".expense-composition-legend");
    const panel = legend.closest("section");
    const trend = [...document.querySelectorAll("section")].find(element => element.querySelector('svg[aria-label="月度报销趋势图"]'));
    return {
      width: legend.clientWidth, scrollWidth: legend.scrollWidth, height: legend.getBoundingClientRect().height,
      panelHeight: panel.getBoundingClientRect().height, trendTop: trend.getBoundingClientRect().top,
      overflowX: getComputedStyle(legend).overflowX,
    };
  });
}

function assertStable(before, after, label) {
  assert.ok(after.scrollWidth <= after.width, `${label}: category highlight must fit the legend (${JSON.stringify(after)})`);
  assert.ok(Math.abs(after.height - before.height) < 1, `${label}: legend height changed`);
  assert.ok(Math.abs(after.panelHeight - before.panelHeight) < 1, `${label}: composition panel height changed`);
  assert.ok(Math.abs(after.trendTop - before.trendTop) < 1, `${label}: trend section moved`);
}

try {
  for (const width of [1920, 1440, 1024]) {
    const { context, page } = await fixture(width);
    for (const [scope, label] of [["personal", "个人报表"], ["department", "部门报表"], ["company", "公司报表"]]) {
      await page.getByRole("button", { name: label, exact: true }).click();
      const legend = page.locator(".expense-composition-legend");
      await legend.scrollIntoViewIfNeeded();
      const panel = legend.locator("xpath=ancestor::section[1]");
      const rows = legend.locator(".expense-composition-row");
      for (let index = 0; index < await rows.count(); index += 1) {
        await panel.locator("header").hover();
        await page.waitForTimeout(200);
        const before = await measure(page);
        const row = rows.nth(index);
        const name = await row.locator("span[title]").getAttribute("title");
        await row.hover();
        await page.waitForTimeout(200);
        assertStable(before, await measure(page), `${width}/${scope}/${name}/hover`);
        assert.equal(await page.locator(".expense-donut-center span").textContent(), name);
        assert.equal(await page.locator(".expense-donut-segment-active").count(), 1);
        await panel.locator("header").hover();
        await page.waitForTimeout(200);
        const beforeFocus = await measure(page);
        await row.focus();
        await page.waitForTimeout(200);
        assertStable(beforeFocus, await measure(page), `${width}/${scope}/${name}/focus`);
        await row.evaluate(element => element.blur());
      }
      // Entering a sector must give the same stable layout as entering its legend row.
      await panel.locator("header").hover();
      await page.waitForTimeout(200);
      const beforeSector = await measure(page);
      await page.locator(".expense-donut-segment").nth(1).dispatchEvent("mouseenter");
      await page.waitForTimeout(200);
      assertStable(beforeSector, await measure(page), `${width}/${scope}/sector`);
      if (artifactDir && width === 1920 && scope === "department") {
        await mkdir(artifactDir, { recursive: true });
        await panel.screenshot({ path: `${artifactDir}/composition-hover-${width}.png` });
      }
    }
    console.log(`PASS ${width}: personal, department and company hover/focus keep panel and trend positions stable.`);
    await context.close();
  }
  {
    const { context, page } = await fixture(1440, true);
    const legend = page.locator(".expense-composition-legend");
    assert.ok(await legend.evaluate(element => element.scrollHeight > element.clientHeight), "large category lists retain vertical scrolling");
    await legend.evaluate(element => { element.scrollTop = element.scrollHeight; });
    assert.ok(await legend.evaluate(element => element.scrollTop > 0));
    await legend.locator(".expense-composition-row").last().hover();
    await page.waitForTimeout(200);
    const metrics = await measure(page);
    assert.ok(metrics.scrollWidth <= metrics.width, "scrolled category lists have no horizontal overflow");
    console.log("PASS many categories: vertical scrolling and the last category remain available.");
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log("All APIs intercepted in isolated browser contexts; no production data reads or writes.");
} finally {
  await browser.close();
}
