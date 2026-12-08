import assert from "node:assert/strict";
import { mkdtemp } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const frontendRoot = fileURLToPath(new URL("..", import.meta.url));
const artifactDir = await mkdtemp(path.join(tmpdir(), "task-mindmap-search-"));
const session = {
  sessionId: "isolated-mindmap-search-fixture",
  userId: "search-user",
  nick: "搜索测试员",
  name: "搜索测试员",
  loginType: "workbench",
  canManageApp: true,
  canUseSystemAdmin: true,
  isSystemAdmin: true,
};
const tasks = [
  {
    id: "23",
    content: "合同准备",
    detailText: "检查附件条款和章程",
    assignees: [{ userId: "person-1", userName: "小明" }],
    originUserId: "search-user",
    originUserName: "搜索测试员",
    createdByName: "搜索测试员",
    originScope: "company",
    canViewDetails: true,
    canEditTask: true,
    canDeleteTask: true,
    workflowState: "processing",
    workflowStage: "processing",
    estimatedCompletionDate: "2026-09-18",
    version: 3,
    locationCount: 2,
    createdAt: "2026-09-17T00:00:00Z",
  },
  {
    id: "24",
    content: "合同确认",
    detailText: "核对收件情况",
    assignees: [{ userId: "person-2", userName: "小红" }],
    originUserId: "search-user",
    originUserName: "搜索测试员",
    originScope: "company",
    canViewDetails: true,
    canEditTask: true,
    workflowState: "pending_confirmation",
    version: 1,
    createdAt: "2026-09-17T00:00:00Z",
  },
  {
    id: "25",
    content: "根级巡检",
    detailText: "直接挂在固定根的一级任务",
    assignees: [{ userId: "person-3", userName: "小李" }],
    originUserId: "search-user",
    originUserName: "搜索测试员",
    originScope: "company",
    canViewDetails: true,
    canEditTask: true,
    workflowState: "processing",
    workflowStage: "processing",
    version: 1,
    createdAt: "2026-09-17T00:00:00Z",
  },
];
const categories = [
  { id: "11", name: "合同标签一", treeScope: "company", permissionLevel: "manage", canView: true, canManage: true, sortOrder: 1 },
  { id: "12", name: "合同标签二", treeScope: "company", permissionLevel: "manage", canView: true, canManage: true, sortOrder: 2 },
];
const departments = [{
  id: "department-1",
  name: "产品研发部",
  managerUserId: "search-user",
  members: [{ id: "search-user", name: "搜索测试员" }],
  children: [],
}];
const nodes = [
  { id: "101", taskId: "23", categoryId: "11", sortOrder: 1 },
  { id: "205", taskId: "23", categoryId: "12", sortOrder: 1 },
  { id: "301", taskId: "24", parentNodeId: "205", categoryId: "12", sortOrder: 1 },
  { id: "401", taskId: "25", sortOrder: 3 },
].map((node) => ({
  ...node,
  treeScope: "company",
  version: 1,
  canViewDetails: true,
  canEditTask: true,
  canMoveNode: true,
  canRemoveNode: true,
  canCreateNode: true,
}));

let workspaceDelay = 0;
const unexpectedRequests = [];
const browserErrors = [];
const server = await createServer({
  root: frontendRoot,
  configFile: path.join(frontendRoot, "vite.config.ts"),
  server: { host: "127.0.0.1", port: 0, strictPort: false },
});
let browser;

async function waitCounter(page, value) {
  await page.waitForFunction((expected) => (
    document.querySelector('[data-ai-status="task.mindmap.search.position"]')?.textContent === expected
  ), value);
}

async function waitCentered(page, nodeId, detail = false) {
  await page.waitForFunction(({ expectedId, withDetail }) => {
    const canvas = document.querySelector('[data-ai-surface="task.tree"]');
    const node = [...document.querySelectorAll("[data-node-id]")].find((element) => (
      element.dataset.nodeId === expectedId
    ));
    if (!canvas || !node || canvas.dataset.viewAnimating === "true") return false;
    const canvasRect = canvas.getBoundingClientRect();
    const nodeRect = node.getBoundingClientRect();
    const panel = document.querySelector('[data-platform-detail-presentation="drawer"][aria-labelledby="task-node-detail-title"] .platform-detail-drawer-panel');
    const right = withDetail && panel ? Math.min(canvasRect.right, panel.getBoundingClientRect().left) : canvasRect.right;
    return Math.abs(nodeRect.x + nodeRect.width / 2 - (canvasRect.left + right) / 2) < 3
      && Math.abs(nodeRect.y + nodeRect.height / 2 - (canvasRect.top + canvasRect.bottom) / 2) < 3;
  }, { expectedId: nodeId, withDetail: detail });
}

function node(page, id) {
  return page.locator(`[data-node-id="${id}"]`);
}

function nodeDimensions(page) {
  return page.evaluate(() => [...document.querySelectorAll("[data-node-id]")].map((element) => ({
    id: element.dataset.nodeId,
    width: element.offsetWidth,
    height: element.offsetHeight,
  })));
}

function nodeSurfaceStyles(page, ids) {
  return page.evaluate((nodeIds) => Object.fromEntries(nodeIds.map((id) => {
    const element = [...document.querySelectorAll("[data-node-id]")].find((candidate) => (
      candidate.dataset.nodeId === id
    ));
    if (!element) throw new Error(`Missing node ${id}`);
    const style = getComputedStyle(element);
    return [id, {
      backgroundColor: style.backgroundColor,
      borderColor: style.borderColor,
      boxShadow: style.boxShadow,
    }];
  })), ids);
}

function searchDecoration(page, id) {
  return node(page, id).evaluate((element) => {
    const position = element.closest(".mind-node-position");
    if (!position) throw new Error(`Missing node position for ${element.dataset.nodeId}`);
    const style = getComputedStyle(position, "::after");
    const positionStyle = getComputedStyle(position);
    return {
      state: position.dataset.searchState || "",
      current: position.dataset.searchCurrent || "",
      boxShadow: style.boxShadow,
      inset: [style.top, style.right, style.bottom, style.left],
      isolation: positionStyle.isolation,
      pointerEvents: style.pointerEvents,
      zIndex: style.zIndex,
    };
  });
}

function assertSearchDecoration(actual, { current, label }) {
  assert.equal(actual.state, "match", `${label} is not marked as a search match`);
  assert.equal(actual.current, current ? "true" : "", `${label} current-result state is wrong`);
  assert.deepEqual(actual.inset, ["0px", "0px", "0px", "0px"], `${label} decoration must track the node box`);
  assert.equal(actual.isolation, "isolate", `${label} wrapper must isolate the negative decoration layer`);
  assert.equal(actual.pointerEvents, "none", `${label} decoration must not block interaction`);
  assert.equal(actual.zIndex, "-1", `${label} decoration must stay below selection and detail cues`);
  assert.match(actual.boxShadow, /rgb\(255, 255, 255\) 0px 0px 0px 2px/, `${label} is missing the 2px white separator`);
  if (current) {
    assert.match(actual.boxShadow, /rgb\(6, 182, 212\) 0px 0px 0px 5px/, `${label} is missing the bright-cyan current backplate`);
    assert.match(actual.boxShadow, /rgb\(14, 116, 144\) 0px 0px 0px 6px/, `${label} is missing the dark-cyan current edge`);
  } else {
    assert.match(actual.boxShadow, /rgb\(207, 250, 254\) 0px 0px 0px 5px/, `${label} is missing the pale-cyan match backplate`);
  }
}

async function mindMapSearchGeometry(page, { includePopover = false, includeDepartment = false } = {}) {
  return page.evaluate(({ withPopover, withDepartment }) => {
    const getRect = (selector) => {
      const element = document.querySelector(selector);
      if (!element) throw new Error(`Missing geometry target: ${selector}`);
      const { x, y, width, height, right, bottom } = element.getBoundingClientRect();
      return { x, y, width, height, right, bottom };
    };
    const geometry = {
      viewport: { width: window.innerWidth, height: window.innerHeight },
      toolbar: getRect(".mvp-action-bar"),
      canvas: getRect('[data-ai-surface="task.tree"]'),
      leading: getRect(".mvp-action-leading"),
      filter: getRect('[data-ai-field="task.mindmap.workflow-filter"]'),
      trigger: getRect('[data-ai-action="task.mindmap.search.toggle"]'),
      undo: getRect('[data-ai-action="task.undo"]'),
      refresh: getRect('[data-ai-action="task.refresh"]'),
    };
    if (withDepartment) {
      geometry.department = getRect('[data-ai-field="task.department-scope"]');
    }
    if (withPopover) {
      Object.assign(geometry, {
        popover: getRect('[data-ai-surface="task.mindmap.search.popover"]'),
        field: getRect('[data-ai-field="task.mindmap.search"]'),
        counter: getRect('[data-ai-status="task.mindmap.search.position"]'),
        previous: getRect('[data-ai-action="task.mindmap.search.previous"]'),
        next: getRect('[data-ai-action="task.mindmap.search.next"]'),
        close: getRect('[data-ai-action="task.mindmap.search.close"]'),
      });
    }
    return geometry;
  }, { withPopover: includePopover, withDepartment: includeDepartment });
}

function assertToolbarDidNotMove(closed, open, label) {
  const keys = ["toolbar", "canvas", "leading", "filter", "trigger", "undo", "refresh"];
  if (closed.department || open.department) keys.push("department");
  for (const key of keys) {
    assert.deepEqual(open[key], closed[key], `${key} moved when search opened in ${label}`);
  }
}

function assertPopoverOverlayGeometry(geometry, label, { includeDepartment = false } = {}) {
  const verticalGap = geometry.popover.y - geometry.trigger.bottom;
  const heightScale = geometry.popover.height / 32;
  assert.equal(geometry.popover.height, 45, `search popover height changed in ${label}`);
  assert.ok(
    Math.abs(heightScale - 1.4) <= 0.01,
    `search popover is not approximately 140% of its former 32px height in ${label}: ${heightScale * 100}%`,
  );
  assert.ok(verticalGap >= 4 && verticalGap <= 12, `search popover is not below its trigger in ${label}: ${verticalGap}px gap`);
  assert.ok(
    Math.abs(geometry.popover.right - geometry.trigger.right) <= 1,
    `search popover is not right-aligned with its trigger in ${label}`,
  );
  assert.ok(geometry.popover.y >= geometry.toolbar.bottom, `search popover still occupies the toolbar row in ${label}`);
  assert.ok(geometry.popover.x >= geometry.canvas.x, `search popover clips the mind-map's left edge in ${label}`);
  assert.ok(geometry.popover.right <= geometry.canvas.right, `search popover clips the mind-map's right edge in ${label}`);
  assert.ok(geometry.popover.y >= geometry.canvas.y, `search popover clips the mind-map's top edge in ${label}`);
  assert.ok(geometry.popover.bottom <= geometry.canvas.bottom, `search popover clips the mind-map's bottom edge in ${label}`);
  assert.ok(geometry.popover.y - geometry.canvas.y <= 16, `search popover is not at the top of the mind-map in ${label}`);
  assert.ok(geometry.popover.x >= geometry.canvas.x + geometry.canvas.width / 2, `search popover is not in the mind-map's right half in ${label}`);
  if (includeDepartment) {
    assert.ok(geometry.filter.right <= geometry.department.x, `department picker overlaps workflow filters in ${label}`);
    assert.ok(geometry.department.x >= geometry.toolbar.x, `department picker clips the toolbar's left edge in ${label}`);
    assert.ok(geometry.department.right <= geometry.toolbar.right, `department picker clips the toolbar's right edge in ${label}`);
    assert.ok(geometry.department.right <= geometry.trigger.x, `department picker overlaps the search trigger in ${label}`);
  } else {
    assert.ok(geometry.filter.right <= geometry.trigger.x, `workflow filters overlap the search trigger in ${label}`);
  }
  assert.ok(geometry.trigger.right <= geometry.undo.x, `search trigger overlaps undo in ${label}`);
  assert.ok(geometry.undo.right <= geometry.refresh.x, `undo overlaps refresh in ${label}`);
  assert.ok(geometry.refresh.right <= geometry.viewport.width, `refresh clips the viewport in ${label}`);
  assert.ok(geometry.field.width > 75, `search field is unusably narrow in ${label}`);
  const controlKeys = ["field", "counter", "previous", "next", "close"];
  for (const [index, key] of controlKeys.entries()) {
    const control = geometry[key];
    assert.ok(
      control.y >= geometry.popover.y && control.bottom <= geometry.popover.bottom,
      `${key} clips the search popover vertically in ${label}`,
    );
    const following = geometry[controlKeys[index + 1]];
    if (following) assert.ok(control.right <= following.x, `${key} overlaps ${controlKeys[index + 1]} in ${label}`);
  }
  assert.ok(geometry.close.right <= geometry.popover.right, `close button clips the search popover in ${label}`);
}

try {
  await server.listen();
  const address = server.httpServer.address();
  const origin = `http://127.0.0.1:${address.port}`;
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  await context.addInitScript((value) => {
    sessionStorage.setItem("mj_program_login_session", JSON.stringify(value));
  }, session);
  await context.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const pathname = url.pathname.replace(/\/+$/, "");
    const respond = (body) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
    if (request.method() !== "GET") {
      unexpectedRequests.push(`${request.method()} ${url.pathname}`);
      await route.abort("blockedbyclient");
      return;
    }
    if (pathname === "/api/auth/session/validate" || pathname === "/api/task-management/session") {
      await respond(session);
      return;
    }
    if (pathname === "/api/feedback/task-summary") {
      await respond({ awaitingConfirmationCount: 0, inProgressCount: 0 });
      return;
    }
    if (pathname === "/api/task-management/workspace") {
      if (workspaceDelay) await new Promise((resolve) => setTimeout(resolve, workspaceDelay));
      await respond({
        view: url.searchParams.get("view") || "company",
        departmentId: url.searchParams.get("departmentId") || "",
        treeUserId: url.searchParams.get("userId") || "search-user",
        user: { id: "search-user", name: "搜索测试员" },
        capabilities: { isCompanyAdmin: true, canCreateRootCategory: true, canCreateCompanyTask: true },
        tasks,
        nodes,
        categories,
        departments,
        employees: [],
        revision: "1",
        orgRevision: "1",
      });
      return;
    }
    const taskMatch = pathname.match(/^\/api\/task-management\/tasks\/(23|24|25)$/);
    if (taskMatch) {
      await respond({ item: tasks.find((task) => task.id === taskMatch[1]) });
      return;
    }
    if (/^\/api\/task-management\/tasks\/(23|24|25)\/process-records$/.test(pathname)) {
      await respond({ records: [] });
      return;
    }
    unexpectedRequests.push(`${request.method()} ${url.pathname}`);
    await route.abort("blockedbyclient");
  });

  const page = await context.newPage();
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") console.error("Browser console:", message.text());
  });
  page.on("requestfailed", (request) => console.error("Browser request failed:", request.url(), request.failure()));
  page.on("response", (response) => {
    if (response.status() >= 400) console.error("Browser resource error:", response.status(), response.url());
  });
  await page.goto(`${origin}/task-management/?view=company`);
  const trigger = page.getByRole("button", { name: "搜索", exact: true });
  const popover = page.getByRole("search", { name: "脑图节点搜索" });
  const input = page.getByRole("searchbox", { name: "搜索节点名称、任务详情或人员" });
  const status = page.locator('[data-ai-status="task.mindmap.search.position"]');
  const previous = page.getByRole("button", { name: "上一个搜索结果" });
  const next = page.getByRole("button", { name: "下一个搜索结果" });
  const close = page.getByRole("button", { name: "关闭节点搜索" });
  const current = page.locator('[data-search-current="true"]');
  const matched = page.locator('[data-search-state="match"]');
  const dimmed = page.locator('[data-search-state="muted"]');

  const companyRoot = node(page, "scope-root:company");
  await companyRoot.waitFor();
  await node(page, "category:11").waitFor();
  await node(page, "category:12").waitFor();
  await node(page, "task:401").waitFor();
  assert.deepEqual(
    (await page.locator("[data-node-id]").evaluateAll((elements) => (
      elements.map((element) => element.dataset.nodeId).sort()
    ))),
    ["category:11", "category:12", "scope-root:company", "task:401"],
    "initial mind map must show fixed roots and their immediate children only",
  );
  assert.equal(await node(page, "task:101").count(), 0, "first category descendants must start collapsed");
  assert.equal(await node(page, "task:205").count(), 0, "second category descendants must start collapsed");
  assert.equal(await node(page, "task:301").count(), 0, "deep task descendants must start collapsed");
  const rootCollapseButton = page.getByRole("button", { name: "收起公司", exact: true });
  await rootCollapseButton.waitFor();
  assert.equal(await rootCollapseButton.getAttribute("aria-expanded"), "true", "fixed root must start expanded");

  assert.equal(await companyRoot.getAttribute("data-fixed-root"), "true");
  assert.equal(await companyRoot.getAttribute("data-drag-enabled"), null, "fixed root must not be draggable");
  assert.equal(await companyRoot.getAttribute("aria-grabbed"), null, "fixed root must not expose a drag state");
  await companyRoot.click({ button: "right" });
  const rootMenu = page.getByRole("menu", { name: "公司操作" });
  await rootMenu.waitFor();
  assert.equal(await rootMenu.getByRole("menuitem", { name: "新增标签", exact: true }).count(), 1);
  assert.equal(await rootMenu.getByRole("menuitem", { name: "新增根标签", exact: true }).count(), 0);
  const rootMenuLabels = (await rootMenu.getByRole("menuitem").allTextContents()).map((label) => label.trim());
  assert.equal(
    rootMenuLabels.some((label) => /改名|重命名|移动|剪切|删除|移除/.test(label)),
    false,
    `fixed root exposes a forbidden operation: ${rootMenuLabels.join(" / ")}`,
  );
  await page.keyboard.press("Escape");
  await rootMenu.waitFor({ state: "detached" });
  await companyRoot.dblclick();
  assert.equal(await page.locator('[data-node-editor="name"]').count(), 0, "fixed root must not enter rename mode");

  await page.getByRole("button", { name: "展开合同标签一", exact: true }).click();
  await node(page, "task:101").waitFor();
  await page.getByRole("button", { name: "展开合同标签二", exact: true }).click();
  await node(page, "task:205").waitFor();
  assert.equal(await node(page, "task:301").count(), 0, "expanding a category must not also expand its child task");
  await page.getByRole("button", { name: "展开合同准备", exact: true }).click();
  await node(page, "task:301").waitFor();
  await trigger.waitFor();
  assert.equal((await trigger.textContent()).trim(), "搜索");
  assert.match(await trigger.locator("svg").getAttribute("class"), /lucide-search/);
  assert.equal(await trigger.locator("svg").getAttribute("aria-hidden"), "true");
  assert.equal(await trigger.getAttribute("aria-expanded"), "false");
  assert.equal(await popover.count(), 0);
  assert.equal(await input.count(), 0);
  assert.equal(await status.count(), 0);
  const initialClosedGeometry = await mindMapSearchGeometry(page);

  await trigger.click();
  assert.equal(await popover.count(), 1);
  await input.waitFor();
  await waitCounter(page, "");
  assert.equal(await trigger.getAttribute("aria-expanded"), "true");
  assert.equal(await input.evaluate((element) => element === document.activeElement), true);
  const initialOpenGeometry = await mindMapSearchGeometry(page, { includePopover: true });
  assertToolbarDidNotMove(initialClosedGeometry, initialOpenGeometry, "company 1440 initial state");
  assertPopoverOverlayGeometry(initialOpenGeometry, "company 1440 initial state");

  // Clicking the canvas is intentionally not a dismissal gesture.
  await node(page, "task:101").click();
  assert.equal(await popover.count(), 1);
  assert.equal(await trigger.getAttribute("aria-expanded"), "true");
  assert.match(await node(page, "task:101").getAttribute("aria-label"), /已选中/);
  await page.waitForFunction(() => {
    const element = [...document.querySelectorAll("[data-node-id]")].find((candidate) => (
      candidate.dataset.nodeId === "task:101"
    ));
    return getComputedStyle(element).boxShadow.includes("rgb(22, 119, 255) 0px 0px 0px 2px");
  });
  const dimensionsBeforeSearch = await nodeDimensions(page);
  const surfaceNodeIds = ["scope-root:company", "category:11", "task:101"];
  const surfacesBeforeSearch = await nodeSurfaceStyles(page, surfaceNodeIds);
  await input.fill("合同");
  await waitCounter(page, "1/5");
  assert.match(await status.textContent(), /^\d+\/\d+$/);
  assert.equal(await matched.count(), 5);
  assert.equal(await current.count(), 1);
  assert.equal(await current.locator('[data-node-id="category:11"]').count(), 1);
  assert.equal(await dimmed.count(), 2);
  await waitCentered(page, "category:11");
  assert.deepEqual(await nodeDimensions(page), dimensionsBeforeSearch);
  const surfacesDuringSearch = await nodeSurfaceStyles(page, surfaceNodeIds);
  assert.deepEqual(surfacesDuringSearch, surfacesBeforeSearch);
  assert.match(surfacesDuringSearch["task:101"].boxShadow, /rgb\(22, 119, 255\) 0px 0px 0px 2px/, "selected task lost its blue selection cue during search");
  assertSearchDecoration(await searchDecoration(page, "category:11"), { current: true, label: "category current result" });
  assertSearchDecoration(await searchDecoration(page, "category:12"), { current: false, label: "category ordinary match" });
  assertSearchDecoration(await searchDecoration(page, "task:101"), { current: false, label: "task ordinary match" });
  assert.equal(await input.evaluate((element) => element === document.activeElement), true);
  assert.match(await node(page, "task:101").getAttribute("aria-label"), /已选中/);
  assert.equal(await page.getByRole("button", { name: "关闭节点详情" }).count(), 0);

  await next.click();
  await waitCounter(page, "2/5");
  await waitCentered(page, "task:101");
  assertSearchDecoration(await searchDecoration(page, "task:101"), { current: true, label: "task current result" });
  await previous.click();
  await waitCounter(page, "1/5");
  await previous.click();
  await waitCounter(page, "5/5");
  await waitCentered(page, "task:301");
  await input.press("Enter");
  await waitCounter(page, "1/5");
  await input.press("Shift+Enter");
  await waitCounter(page, "5/5");
  assert.equal(await input.evaluate((element) => element === document.activeElement), true);

  // The far-right X closes the popover, clears the query/highlights, and restores trigger focus.
  await close.click();
  await popover.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.matches('[data-ai-action="task.mindmap.search.toggle"]'));
  assert.equal(await trigger.getAttribute("aria-expanded"), "false");
  assert.equal(await input.count(), 0);
  assert.equal(await status.count(), 0);
  assert.equal(await matched.count(), 0);
  assert.equal(await dimmed.count(), 0);
  assert.equal(await current.count(), 0);

  await trigger.click();
  await input.waitFor();
  await waitCounter(page, "");
  assert.equal(await input.inputValue(), "");
  assert.equal(await input.evaluate((element) => element === document.activeElement), true);

  await input.fill("合同 附件 小明");
  await waitCounter(page, "1/2");
  assert.equal(await matched.count(), 2);
  await waitCentered(page, "task:101");
  await input.fill("标签二");
  await waitCounter(page, "1/1");
  await waitCentered(page, "category:12");
  await input.fill("公司");
  await waitCounter(page, "1/1");
  await waitCentered(page, "scope-root:company");
  assert.deepEqual(await nodeSurfaceStyles(page, surfaceNodeIds), surfacesBeforeSearch);
  assertSearchDecoration(await searchDecoration(page, "scope-root:company"), { current: true, label: "root current result" });
  await input.fill("不存在的字符");
  await waitCounter(page, "0/0");
  assert.equal(await previous.isDisabled(), true);
  assert.equal(await next.isDisabled(), true);
  assert.equal(await current.count(), 0);

  await input.press("Escape");
  await popover.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.matches('[data-ai-action="task.mindmap.search.toggle"]'));
  assert.equal(await trigger.getAttribute("aria-expanded"), "false");
  assert.equal(await input.count(), 0);
  assert.equal(await status.count(), 0);
  assert.equal(await matched.count(), 0);
  assert.equal(await dimmed.count(), 0);
  assert.equal(await current.count(), 0);

  await trigger.click();
  await input.waitFor();
  await waitCounter(page, "");
  assert.equal(await input.inputValue(), "");
  assert.equal(await input.evaluate((element) => element === document.activeElement), true);

  await input.fill("合同标签二");
  await waitCounter(page, "1/1");
  await waitCentered(page, "category:12");
  await page.getByRole("button", { name: "收起合同标签二", exact: true }).click();
  assert.equal(await node(page, "task:205").count(), 0);
  await input.fill("核对");
  await waitCounter(page, "1/1");
  await node(page, "task:301").waitFor();
  await waitCentered(page, "task:301");
  assert.match(await node(page, "task:101").getAttribute("aria-label"), /已选中/);
  assert.equal(await input.evaluate((element) => element === document.activeElement), true);

  await input.fill("合同");
  await waitCounter(page, "1/5");
  await waitCentered(page, "category:11");
  await page.getByRole("button", { name: /合同标签一，标签/ }).click({ button: "right" });
  await page.getByRole("menuitem", { name: "详情", exact: true }).click();
  await page.getByRole("button", { name: "关闭节点详情" }).waitFor();
  await input.fill("小红");
  await waitCounter(page, "1/1");
  await waitCentered(page, "task:301", true);
  assert.equal(await page.locator("#task-node-detail-title").textContent(), "合同标签一");
  assert.equal(await input.evaluate((element) => element === document.activeElement), true);
  await page.getByRole("button", { name: "关闭节点详情" }).click();

  workspaceDelay = 450;
  await input.fill("核对");
  await page.getByRole("button", { name: "刷新工作区", exact: true }).click();
  await node(page, "task:301").waitFor();
  await waitCounter(page, "1/1");
  await waitCentered(page, "task:301");
  workspaceDelay = 0;

  await input.fill("合同");
  await waitCounter(page, "1/5");
  await waitCentered(page, "category:11");
  const screenshots = [];
  const geometries = { company: {}, department: {} };
  for (const width of [1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await input.fill("");
    await waitCounter(page, "");
    await input.fill("合同");
    await waitCounter(page, "1/5");
    await waitCentered(page, "category:11");

    await close.click();
    await popover.waitFor({ state: "detached" });
    await page.waitForFunction(() => document.activeElement?.matches('[data-ai-action="task.mindmap.search.toggle"]'));
    const closedGeometry = await mindMapSearchGeometry(page);
    const closedScreenshot = path.join(artifactDir, `mindmap-search-closed-${width}.png`);
    await page.screenshot({ path: closedScreenshot });
    screenshots.push(closedScreenshot);

    await trigger.click();
    await input.waitFor();
    await input.fill("合同");
    await waitCounter(page, "1/5");
    await waitCentered(page, "category:11");
    const openGeometry = await mindMapSearchGeometry(page, { includePopover: true });
    const openScreenshot = path.join(artifactDir, `mindmap-search-open-${width}.png`);
    await page.screenshot({ path: openScreenshot });
    screenshots.push(openScreenshot);
    assertToolbarDidNotMove(closedGeometry, openGeometry, `company ${width}`);
    assertPopoverOverlayGeometry(openGeometry, `company ${width}`);
    geometries.company[width] = { closed: closedGeometry, open: openGeometry };
  }

  await close.click();
  await popover.waitFor({ state: "detached" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "部门", exact: true }).click();
  await page.waitForFunction(() => (
    new URL(window.location.href).searchParams.get("view") === "department"
    && document.querySelector('[data-ai-field="task.department-scope"]')
  ));
  const departmentClosedGeometry = await mindMapSearchGeometry(page, { includeDepartment: true });
  const departmentClosedScreenshot = path.join(artifactDir, "mindmap-search-department-closed-1440.png");
  await page.screenshot({ path: departmentClosedScreenshot });
  screenshots.push(departmentClosedScreenshot);

  await trigger.click();
  await input.waitFor();
  await waitCounter(page, "");
  const departmentOpenGeometry = await mindMapSearchGeometry(page, { includePopover: true, includeDepartment: true });
  const departmentOpenScreenshot = path.join(artifactDir, "mindmap-search-department-open-1440.png");
  await page.screenshot({ path: departmentOpenScreenshot });
  screenshots.push(departmentOpenScreenshot);
  assertToolbarDidNotMove(departmentClosedGeometry, departmentOpenGeometry, "department 1440");
  assertPopoverOverlayGeometry(departmentOpenGeometry, "department 1440", { includeDepartment: true });

  await close.click();
  await popover.waitFor({ state: "detached" });
  await page.waitForFunction(() => document.activeElement?.matches('[data-ai-action="task.mindmap.search.toggle"]'));
  const departmentRestoredGeometry = await mindMapSearchGeometry(page, { includeDepartment: true });
  assert.deepEqual(departmentRestoredGeometry, departmentClosedGeometry, "department toolbar did not fully restore after closing search");
  const departmentPicker = page.getByRole("combobox", { name: "当前部门" });
  assert.equal(await departmentPicker.isVisible(), true);
  assert.equal(await departmentPicker.isEnabled(), true);
  await departmentPicker.click();
  const departmentListbox = page.getByRole("listbox", { name: "当前部门" });
  await departmentListbox.waitFor();
  assert.equal(await departmentListbox.getByRole("option", { name: "产品研发部" }).count(), 1);
  await departmentPicker.press("Escape");
  await departmentListbox.waitFor({ state: "detached" });
  const departmentRestoredScreenshot = path.join(artifactDir, "mindmap-search-department-restored-1440.png");
  await page.screenshot({ path: departmentRestoredScreenshot });
  screenshots.push(departmentRestoredScreenshot);
  geometries.department[1440] = {
    closed: departmentClosedGeometry,
    open: departmentOpenGeometry,
    restored: departmentRestoredGeometry,
  };

  assert.deepEqual(unexpectedRequests, []);
  assert.deepEqual(browserErrors, []);
  console.log(JSON.stringify({
    result: "passed",
    checks: ["initial-expanded-fixed-root-with-first-level", "fixed-root-menu-and-immutability", "one-level-at-a-time-expand", "compact-search-trigger", "popover-below-trigger-and-focused", "outside-click-preserved", "x-close-clear-and-refocus", "escape-close-clear-and-refocus", "empty-reopen-counter-blank", "categories-and-root", "5-position-counter", "previous-next-wrap", "enter-shift-enter", "mixed-title-detail-person", "no-results-counter-0-of-0", "collapsed-child-expand-and-center", "selection-detail-and-focus-preserved", "search-no-node-dimension-shift", "search-surface-colors-preserved", "search-cyan-decoration-across-node-types", "refresh-readiness", "popover-over-mindmap-and-controls-separated", "toolbar-layout-stable", "department-picker-restored-and-operable", "isolated-api-no-writes"],
    screenshots,
    geometries,
  }, null, 2));
} catch (error) {
  if (browser) {
    const pages = browser.contexts().flatMap((context) => context.pages());
    await pages[0]?.screenshot({ path: path.join(artifactDir, "failure.png") }).catch(() => {});
    console.error("Current fixture state", await pages[0]?.evaluate(() => ({
      body: document.body.innerText.slice(0, 3500),
      counter: document.querySelector('[data-ai-status="task.mindmap.search.position"]')?.textContent,
      nodes: [...document.querySelectorAll("[data-node-id]")].map((element) => ({ id: element.dataset.nodeId, label: element.getAttribute("aria-label") })),
    })).catch(() => null));
  }
  console.error(JSON.stringify({ artifactDir, unexpectedRequests, browserErrors }));
  throw error;
} finally {
  await browser?.close();
  await server.close();
}
