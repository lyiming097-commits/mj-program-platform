import assert from "node:assert/strict";
import { mkdtemp } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";
import { createServer } from "vite";

const frontendRoot = fileURLToPath(new URL("..", import.meta.url));
const artifactDir = await mkdtemp(path.join(tmpdir(), "task-mindmap-minimap-"));
const session = {
  sessionId: "isolated-mindmap-minimap-fixture",
  userId: "minimap-user",
  nick: "缩略图测试员",
  name: "缩略图测试员",
  loginType: "workbench",
  canManageApp: true,
  canUseSystemAdmin: true,
  isSystemAdmin: true,
};

const categories = [];
const tasks = [];
const nodes = [];

for (let index = 1; index <= 28; index += 1) {
  const suffix = String(index).padStart(2, "0");
  const categoryId = `category-${suffix}`;
  const taskId = `task-${suffix}`;
  const nodeId = `node-${suffix}`;
  categories.push({
    id: categoryId,
    name: `一级标签 ${suffix}`,
    parentId: null,
    treeScope: "company",
    permissionLevel: "manage",
    canView: true,
    canManage: true,
    sortOrder: index,
  });
  tasks.push({
    id: taskId,
    content: `一级任务 ${suffix}`,
    detailText: `用于验证纵向缩略图范围 ${suffix}`,
    assignees: [{ userId: "minimap-user", userName: "缩略图测试员" }],
    originUserId: "minimap-user",
    originUserName: "缩略图测试员",
    createdByName: "缩略图测试员",
    originScope: "company",
    canViewDetails: true,
    canEditTask: true,
    canDeleteTask: true,
    workflowState: "processing",
    workflowStage: "processing",
    version: 1,
    createdAt: "2026-09-17T00:00:00Z",
  });
  nodes.push({
    id: nodeId,
    taskId,
    categoryId,
    sortOrder: 1,
  });
}

let deepParentId = "category-01";
for (let depth = 1; depth <= 8; depth += 1) {
  const categoryId = `deep-category-${depth}`;
  categories.push({
    id: categoryId,
    name: `横向层级 ${depth}`,
    parentId: deepParentId,
    treeScope: "company",
    permissionLevel: "manage",
    canView: true,
    canManage: true,
    sortOrder: depth + 1,
  });
  deepParentId = categoryId;
}

tasks.push({
  id: "deep-task",
  content: "最深层任务",
  detailText: "用于验证横向缩略图范围",
  assignees: [{ userId: "minimap-user", userName: "缩略图测试员" }],
  originUserId: "minimap-user",
  originUserName: "缩略图测试员",
  createdByName: "缩略图测试员",
  originScope: "company",
  canViewDetails: true,
  canEditTask: true,
  canDeleteTask: true,
  workflowState: "processing",
  workflowStage: "processing",
  version: 1,
  createdAt: "2026-09-17T00:00:00Z",
});
nodes.push({
  id: "deep-node",
  taskId: "deep-task",
  categoryId: deepParentId,
  sortOrder: 1,
});

for (const node of nodes) {
  Object.assign(node, {
    treeScope: "company",
    version: 1,
    canViewDetails: true,
    canEditTask: true,
    canMoveNode: true,
    canRemoveNode: true,
    canCreateNode: true,
  });
}

const departments = [{
  id: "department-1",
  name: "产品研发部",
  managerUserId: "minimap-user",
  members: [{ id: "minimap-user", name: "缩略图测试员" }],
  children: [],
}];

const unexpectedRequests = [];
const browserErrors = [];
const server = await createServer({
  root: frontendRoot,
  configFile: path.join(frontendRoot, "vite.config.ts"),
  server: { host: "127.0.0.1", port: 0, strictPort: false },
});
let browser;

function approximately(actual, expected, tolerance, message) {
  assert.ok(
    Math.abs(actual - expected) <= tolerance,
    `${message}: expected ${expected} +/- ${tolerance}, received ${actual}`,
  );
}

async function canvasState(page) {
  return page.evaluate(() => {
    const canvas = document.querySelector('[data-ai-surface="task.tree"]');
    const transform = canvas?.querySelector(".mind-canvas-transform");
    const minimap = document.querySelector('[data-ai-surface="task.tree.minimap"]');
    const plot = minimap?.querySelector(".mind-minimap-plot");
    const viewport = minimap?.querySelector("[data-minimap-viewport]");
    if (!canvas || !transform || !minimap || !plot || !viewport) {
      throw new Error("Mind-map or minimap geometry is unavailable");
    }
    const matrix = new DOMMatrixReadOnly(getComputedStyle(transform).transform);
    const canvasRect = canvas.getBoundingClientRect();
    const minimapRect = minimap.getBoundingClientRect();
    const readNumber = (element, name) => {
      const value = Number(element.getAttribute(name));
      if (!Number.isFinite(value)) throw new Error(`Invalid ${name}`);
      return value;
    };
    return {
      panX: matrix.e,
      panY: matrix.f,
      zoom: matrix.a,
      canvas: {
        x: canvasRect.x,
        y: canvasRect.y,
        width: canvasRect.width,
        height: canvasRect.height,
        right: canvasRect.right,
        bottom: canvasRect.bottom,
      },
      minimap: {
        x: minimapRect.x,
        y: minimapRect.y,
        width: minimapRect.width,
        height: minimapRect.height,
        right: minimapRect.right,
        bottom: minimapRect.bottom,
        scale: readNumber(minimap, "data-minimap-scale"),
        minX: readNumber(minimap, "data-world-min-x"),
        minY: readNumber(minimap, "data-world-min-y"),
        maxX: readNumber(minimap, "data-world-max-x"),
        maxY: readNumber(minimap, "data-world-max-y"),
        plotX: readNumber(plot, "x"),
        plotY: readNumber(plot, "y"),
        plotWidth: readNumber(plot, "width"),
        plotHeight: readNumber(plot, "height"),
        background: getComputedStyle(minimap).backgroundColor,
        opacity: Number(getComputedStyle(minimap).opacity),
        plotFill: getComputedStyle(plot).fill,
      },
      viewport: {
        x: readNumber(viewport, "x"),
        y: readNumber(viewport, "y"),
        width: readNumber(viewport, "width"),
        height: readNumber(viewport, "height"),
        worldX: readNumber(viewport, "data-world-x"),
        worldY: readNumber(viewport, "data-world-y"),
        worldWidth: readNumber(viewport, "data-world-width"),
        worldHeight: readNumber(viewport, "data-world-height"),
        fill: getComputedStyle(viewport).fill,
        stroke: getComputedStyle(viewport).stroke,
      },
    };
  });
}

async function minimapPoint(page, svgX, svgY) {
  const box = await page.locator('[data-ai-surface="task.tree.minimap"]').boundingBox();
  if (!box) throw new Error("Minimap is not visible");
  return {
    x: box.x + (svgX / 204) * box.width,
    y: box.y + (svgY / 140) * box.height,
  };
}

async function clickMinimap(page, svgX, svgY) {
  const point = await minimapPoint(page, svgX, svgY);
  await page.mouse.click(point.x, point.y);
}

async function blankCanvasPoint(page) {
  return page.evaluate(() => {
    const canvas = document.querySelector('[data-ai-surface="task.tree"]');
    if (!canvas) throw new Error("Canvas is not visible");
    const rect = canvas.getBoundingClientRect();
    for (let y = rect.top + 28; y < rect.bottom - 28; y += 32) {
      for (let x = rect.left + 28; x < rect.right - 28; x += 32) {
        const target = document.elementFromPoint(x, y);
        if (
          target
          && canvas.contains(target)
          && !target.closest("[data-node-id]")
          && !target.closest('[data-ai-surface="task.tree.minimap"]')
        ) return { x, y };
      }
    }
    throw new Error("No blank canvas point was found");
  });
}

async function zoomUntil(page, targetZoom) {
  const canvas = page.locator('[data-ai-surface="task.tree"]');
  const box = await canvas.boundingBox();
  if (!box) throw new Error("Canvas is not visible");
  await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.45);
  for (let attempt = 0; attempt < 16; attempt += 1) {
    const current = await canvasState(page);
    if (current.zoom >= targetZoom) return current;
    await page.mouse.wheel(0, -100);
    await page.waitForTimeout(35);
  }
  throw new Error(`Could not zoom to ${targetZoom}`);
}

async function zoomUntilMinimapVisible(page, minimap) {
  const canvas = page.locator('[data-ai-surface="task.tree"]');
  const box = await canvas.boundingBox();
  if (!box) throw new Error("Canvas is not visible");
  await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.45);
  for (let attempt = 0; attempt < 16; attempt += 1) {
    if (await minimap.isVisible()) return;
    await page.mouse.wheel(0, -100);
    await page.waitForTimeout(35);
  }
  throw new Error("Could not zoom until the minimap became visible");
}

try {
  await server.listen();
  const address = server.httpServer.address();
  const origin = `http://127.0.0.1:${address.port}`;
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 760 } });
  await context.addInitScript((value) => {
    sessionStorage.setItem("mj_program_login_session", JSON.stringify(value));
  }, session);
  await context.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const pathname = url.pathname.replace(/\/+$/, "");
    const respond = (body) => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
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
      await respond({
        view: url.searchParams.get("view") || "company",
        departmentId: url.searchParams.get("departmentId") || "",
        treeUserId: url.searchParams.get("userId") || "minimap-user",
        user: { id: "minimap-user", name: "缩略图测试员" },
        capabilities: {
          isCompanyAdmin: true,
          canCreateRootCategory: true,
          canCreateCompanyTask: true,
        },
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
    const taskMatch = pathname.match(/^\/api\/task-management\/tasks\/(.+)$/);
    if (taskMatch && !pathname.endsWith("/process-records")) {
      await respond({ item: tasks.find((task) => task.id === taskMatch[1]) });
      return;
    }
    if (/\/process-records$/.test(pathname)) {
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
  await page.goto(`${origin}/task-management/?view=company`);

  const canvas = page.locator('[data-ai-surface="task.tree"]');
  const minimap = page.getByRole("group", { name: "脑图缩略图，拖动亮色区域可移动当前视图" });
  await canvas.waitFor();
  await page.locator('[data-node-id="category:category-01"]').waitFor();

  const firstCategoryBranchToggle = page.getByRole("button", {
    name: "展开一级标签 01",
    exact: true,
  });
  const branchMenu = page.locator('[data-ai-surface="task.node.branch-menu"]');
  const branchToggleBox = await firstCategoryBranchToggle.boundingBox();
  if (!branchToggleBox) throw new Error("First category branch toggle is not visible");
  const transformBeforeBranchDrag = await page.locator(".mind-canvas-transform").evaluate(
    (element) => getComputedStyle(element).transform,
  );
  await page.mouse.move(
    branchToggleBox.x + branchToggleBox.width / 2,
    branchToggleBox.y + branchToggleBox.height / 2,
  );
  await page.mouse.down({ button: "right" });
  await page.mouse.move(
    branchToggleBox.x + branchToggleBox.width / 2 + 28,
    branchToggleBox.y + branchToggleBox.height / 2 + 18,
    { steps: 4 },
  );
  await page.mouse.up({ button: "right" });
  await page.waitForTimeout(100);
  assert.equal(await branchMenu.count(), 0, "right-dragging from the branch toggle must not open its menu");
  assert.notEqual(
    await page.locator(".mind-canvas-transform").evaluate((element) => getComputedStyle(element).transform),
    transformBeforeBranchDrag,
    "right-dragging from the branch toggle must continue to pan the canvas",
  );
  await firstCategoryBranchToggle.click({ button: "right" });
  await branchMenu.waitFor();
  assert.deepEqual(
    await branchMenu.getByRole("menuitem").allTextContents(),
    ["展开逐级", "收起逐级"],
    "the branch toggle context menu must contain only recursive branch actions",
  );
  await page.keyboard.press("Escape");
  await branchMenu.waitFor({ state: "detached" });
  assert.equal(
    await firstCategoryBranchToggle.evaluate((element) => document.activeElement === element),
    true,
    "closing the branch menu with Escape must restore focus to its toggle",
  );
  await firstCategoryBranchToggle.click({ button: "right" });
  await branchMenu.getByRole("menuitem", { name: "展开逐级", exact: true }).click();
  await page.locator('[data-node-id="task:deep-node"]').waitFor();
  await zoomUntilMinimapVisible(page, minimap);
  await minimap.waitFor();

  const mainNodeIds = await page.locator("[data-node-id]").evaluateAll((elements) => (
    elements.map((element) => element.dataset.nodeId).sort()
  ));
  const minimapNodeIds = await page.locator("[data-minimap-node-id]").evaluateAll((elements) => (
    elements.map((element) => element.dataset.minimapNodeId).sort()
  ));
  assert.ok(mainNodeIds.length > 35, "fixture did not produce a large visible tree");
  assert.deepEqual(minimapNodeIds, mainNodeIds, "minimap must render every visible tree node exactly once");
  assert.equal(
    await page.locator("[data-minimap-edge-id]").count(),
    await page.locator(".mind-edge").count(),
    "minimap must render every visible tree edge",
  );

  const initial = await canvasState(page);
  assert.ok(initial.minimap.scale > 0, "minimap scale must be positive");
  assert.ok(initial.minimap.maxX > initial.minimap.minX, "minimap world width must be positive");
  assert.ok(initial.minimap.maxY > initial.minimap.minY, "minimap world height must be positive");
  assert.equal(initial.minimap.width, 204, "minimap width changed");
  assert.equal(initial.minimap.height, 140, "minimap height changed");
  approximately(initial.canvas.right - initial.minimap.right, 20, 1, "minimap right inset is not 20px");
  approximately(initial.canvas.bottom - initial.minimap.bottom, 20, 1, "minimap bottom inset is not 20px");
  approximately(initial.minimap.opacity, 0.5, 0.01, "idle minimap opacity is not 50%");
  await minimap.hover();
  await page.waitForTimeout(180);
  const hoveredOpacity = await minimap.evaluate((element) => Number(getComputedStyle(element).opacity));
  approximately(hoveredOpacity, 1, 0.01, "hovered minimap did not return to full opacity");

  const zoomed = await zoomUntil(page, 0.8);
  assert.ok(zoomed.viewport.width < zoomed.minimap.plotWidth, "horizontal off-screen dark area is missing");
  assert.ok(zoomed.viewport.height < zoomed.minimap.plotHeight, "vertical off-screen dark area is missing");
  assert.notEqual(zoomed.minimap.plotFill, zoomed.viewport.fill, "dark plot and bright viewport use the same fill");
  assert.notEqual(zoomed.viewport.stroke, "none", "bright viewport has no visible outline");
  approximately(zoomed.viewport.worldWidth, zoomed.canvas.width / zoomed.zoom, 1, "viewport world width is not synchronized");
  approximately(zoomed.viewport.worldHeight, zoomed.canvas.height / zoomed.zoom, 1, "viewport world height is not synchronized");

  // Clicking the minimap recenters the current view before testing bidirectional dragging.
  await clickMinimap(
    page,
    zoomed.minimap.plotX + zoomed.minimap.plotWidth / 2,
    zoomed.minimap.plotY + zoomed.minimap.plotHeight / 2,
  );
  const centered = await canvasState(page);
  approximately(centered.viewport.worldX, -centered.panX / centered.zoom, 0.75, "minimap world X disagrees with canvas pan");
  approximately(centered.viewport.worldY, -centered.panY / centered.zoom, 0.75, "minimap world Y disagrees with canvas pan");

  const blank = await blankCanvasPoint(page);
  await page.mouse.move(blank.x, blank.y);
  await page.mouse.down();
  await page.mouse.move(blank.x - 48, blank.y - 32, { steps: 4 });
  await page.mouse.up();
  const afterCanvasPan = await canvasState(page);
  assert.ok(afterCanvasPan.viewport.worldX > centered.viewport.worldX + 30, "main canvas horizontal pan did not update minimap");
  assert.ok(afterCanvasPan.viewport.worldY > centered.viewport.worldY + 20, "main canvas vertical pan did not update minimap");
  approximately(afterCanvasPan.viewport.worldX, -afterCanvasPan.panX / afterCanvasPan.zoom, 0.75, "minimap X did not follow canvas drag");
  approximately(afterCanvasPan.viewport.worldY, -afterCanvasPan.panY / afterCanvasPan.zoom, 0.75, "minimap Y did not follow canvas drag");

  const hitBox = await page.locator("[data-minimap-viewport-hit]").boundingBox();
  if (!hitBox) throw new Error("Minimap viewport hit target is unavailable");
  await page.mouse.move(hitBox.x + hitBox.width / 2, hitBox.y + hitBox.height / 2);
  await page.mouse.down();
  await page.mouse.move(hitBox.x + hitBox.width / 2 + 14, hitBox.y + hitBox.height / 2 + 9, { steps: 4 });
  await page.mouse.up();
  const afterMinimapDrag = await canvasState(page);
  assert.ok(afterMinimapDrag.viewport.worldX > afterCanvasPan.viewport.worldX, "dragging minimap viewport did not move canvas horizontally");
  assert.ok(afterMinimapDrag.viewport.worldY > afterCanvasPan.viewport.worldY, "dragging minimap viewport did not move canvas vertically");
  approximately(afterMinimapDrag.viewport.worldX, -afterMinimapDrag.panX / afterMinimapDrag.zoom, 0.75, "canvas X did not follow minimap drag");
  approximately(afterMinimapDrag.viewport.worldY, -afterMinimapDrag.panY / afterMinimapDrag.zoom, 0.75, "canvas Y did not follow minimap drag");

  const minimapBox = await minimap.boundingBox();
  if (!minimapBox) throw new Error("Minimap is not visible");
  await page.mouse.move(minimapBox.x + minimapBox.width / 2, minimapBox.y + minimapBox.height / 2);
  await page.mouse.wheel(0, -500);
  await page.waitForTimeout(50);
  const afterMinimapWheel = await canvasState(page);
  approximately(afterMinimapWheel.zoom, afterMinimapDrag.zoom, 0.001, "wheel input leaked from minimap to canvas zoom");

  const canvasBox = await canvas.boundingBox();
  if (!canvasBox) throw new Error("Canvas is not visible");
  await page.mouse.move(canvasBox.x + canvasBox.width / 2, canvasBox.y + canvasBox.height / 2);
  await page.mouse.wheel(0, -100);
  await page.waitForTimeout(60);
  const afterZoom = await canvasState(page);
  assert.ok(afterZoom.zoom > afterMinimapWheel.zoom, "canvas wheel did not zoom in");
  assert.ok(afterZoom.viewport.worldWidth < afterMinimapWheel.viewport.worldWidth, "zooming in did not narrow viewport world width");
  assert.ok(afterZoom.viewport.worldHeight < afterMinimapWheel.viewport.worldHeight, "zooming in did not narrow viewport world height");
  assert.ok(afterZoom.viewport.width < afterMinimapWheel.viewport.width, "zooming in did not shrink minimap viewport width");
  assert.ok(afterZoom.viewport.height < afterMinimapWheel.viewport.height, "zooming in did not shrink minimap viewport height");

  await clickMinimap(page, afterZoom.minimap.plotX + 0.5, afterZoom.minimap.plotY + 0.5);
  const topLeft = await canvasState(page);
  approximately(topLeft.viewport.worldX, topLeft.minimap.minX, 1, "minimap viewport escaped the left boundary");
  approximately(topLeft.viewport.worldY, topLeft.minimap.minY, 1, "minimap viewport escaped the top boundary");

  await clickMinimap(
    page,
    topLeft.minimap.plotX + topLeft.minimap.plotWidth - 0.5,
    topLeft.minimap.plotY + topLeft.minimap.plotHeight - 0.5,
  );
  const bottomRight = await canvasState(page);
  approximately(
    bottomRight.viewport.worldX,
    bottomRight.minimap.maxX - bottomRight.viewport.worldWidth,
    1,
    "minimap viewport escaped the right boundary",
  );
  approximately(
    bottomRight.viewport.worldY,
    bottomRight.minimap.maxY - bottomRight.viewport.worldHeight,
    1,
    "minimap viewport escaped the bottom boundary",
  );

  // Detail drawers reduce the actual visible mind-map width; the minimap viewport follows it.
  await page.locator('[data-node-id="category:category-01"]').evaluate((element) => {
    element.dispatchEvent(new MouseEvent("contextmenu", {
      bubbles: true,
      cancelable: true,
      button: 2,
      clientX: 420,
      clientY: 260,
    }));
  });
  const nodeMenu = page.locator('[data-ai-surface="task.node.context-menu"]');
  await nodeMenu.waitFor();
  assert.equal(
    await nodeMenu.getByRole("menuitem", { name: /(?:展开|收起)逐级/ }).count(),
    0,
    "the ordinary node context menu must not duplicate branch controls",
  );
  await page.getByRole("menuitem", { name: "详情", exact: true }).click();
  const closeDetail = page.getByRole("button", { name: "关闭节点详情" });
  await closeDetail.waitFor();
  await page.waitForTimeout(360);
  assert.equal(await minimap.count(), 0, "the minimap must be hidden while node details are open");
  await closeDetail.click();
  await minimap.waitFor();

  const screenshot = path.join(artifactDir, "mindmap-minimap.png");
  await page.screenshot({ path: screenshot });
  assert.deepEqual(unexpectedRequests, []);
  assert.deepEqual(browserErrors, []);
  console.log(JSON.stringify({
    result: "passed",
    checks: [
      "complete-visible-tree",
      "branch-toggle-right-drag-pans-without-menu",
      "fixed-bottom-right",
      "idle-fade-and-hover-reveal",
      "dark-overflow-and-bright-viewport",
      "canvas-pan-updates-minimap",
      "minimap-drag-updates-canvas",
      "minimap-wheel-isolated",
      "zoom-shrinks-viewport",
      "viewport-clamped-to-world",
      "detail-drawer-hides-minimap",
      "isolated-api-no-writes",
    ],
    screenshot,
  }, null, 2));
} catch (error) {
  if (browser) {
    const pages = browser.contexts().flatMap((context) => context.pages());
    await pages[0]?.screenshot({ path: path.join(artifactDir, "failure.png") }).catch(() => {});
    console.error("Current fixture state", await pages[0]?.evaluate(() => ({
      body: document.body.innerText.slice(0, 2500),
      nodes: document.querySelectorAll("[data-node-id]").length,
      minimapNodes: document.querySelectorAll("[data-minimap-node-id]").length,
      minimap: document.querySelector('[data-ai-surface="task.tree.minimap"]')?.outerHTML.slice(0, 1800),
    })).catch(() => null));
  }
  console.error(JSON.stringify({ artifactDir, unexpectedRequests, browserErrors }));
  throw error;
} finally {
  await browser?.close();
  await server.close();
}
