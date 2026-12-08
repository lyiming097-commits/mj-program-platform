import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";

// Supply PLAYWRIGHT_MODULE when Playwright is installed in a shared test tool directory.
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || "playwright");
const root = fileURLToPath(new URL("../", import.meta.url));
const fixtureId = "/__backdrop-regression.js";
const fixture = `
import { createApp, h, ref } from 'vue';
import ElementPlus, { ElDialog, ElDrawer, ElMessageBox } from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import OpportunityWorkbenchDrawer from '/src/components/project/OpportunityWorkbenchDrawer.vue';
import ArchiveAssetPreviewDialog from '/src/components/archive/ArchiveAssetPreviewDialog.vue';
import SystemRoles from '/src/pages/SystemRoles.vue';
createApp({
  setup() {
    const open = ref('');
    const archivePreviewOpen = ref(false);
    const archiveAsset = {
      name: '层级回归.pdf',
      blob: new Blob(['invalid test pdf'], { type: 'application/pdf' }),
    };
    const showBox = () => ElMessageBox.confirm('保留内容', 'MessageBox 回归', { closeOnClickModal: true }).catch(() => {});
    return () => h('main', [
      ...['Dialog', 'Drawer', 'Workbench', 'Roles', 'Guarded'].map(type => h('button', { onClick: () => { open.value = type; } }, '打开 ' + type)),
      h('button', { onClick: () => { open.value = 'PreviewStack'; } }, '打开预览层级'),
      h('button', { onClick: showBox }, '打开 MessageBox'),
      h(ElDialog, { modelValue: open.value === 'Dialog', title: 'Dialog 回归', width: '500px', 'onUpdate:modelValue': () => { open.value = ''; } }, () => h('input', { 'aria-label': 'Dialog 内容', value: '保留内容' })),
      h(ElDrawer, { modelValue: open.value === 'Drawer', title: 'Drawer 回归', size: '400px', 'onUpdate:modelValue': () => { open.value = ''; } }, () => h('input', { 'aria-label': 'Drawer 内容', value: '保留内容' })),
      h(OpportunityWorkbenchDrawer, { modelValue: open.value === 'Workbench', 'onUpdate:modelValue': () => { open.value = ''; } }),
      open.value === 'Roles' ? h(SystemRoles) : null,
      h(ElDialog, { modelValue: open.value === 'Guarded', title: 'Guarded 回归', closeOnClickModal: false, 'onUpdate:modelValue': () => { open.value = ''; } }, () => '不能通过遮罩关闭'),
      h(ElDrawer, {
        modelValue: open.value === 'PreviewStack', title: '方案商品详情', size: '70%',
        zIndex: 3300, appendToBody: true,
        'onUpdate:modelValue': () => { open.value = ''; archivePreviewOpen.value = false; },
      }, () => h('button', { onClick: () => { archivePreviewOpen.value = true; } }, '打开 PDF 预览')),
      h(ArchiveAssetPreviewDialog, {
        open: archivePreviewOpen.value,
        asset: archiveAsset,
        onClose: () => { archivePreviewOpen.value = false; },
      }),
    ]);
  }
}).use(ElementPlus).mount('#app');
`;
const server = await createServer({
  root,
  base: "/",
  server: { host: "127.0.0.1", port: 0 },
  plugins: [{
    name: "backdrop-regression-fixture",
    resolveId(id) { if (id === fixtureId) return id; },
    load(id) { if (id === fixtureId) return fixture; },
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== "/__backdrop-regression") return next();
        res.setHeader("Content-Type", "text/html");
        res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>');
      });
    },
  }],
});

let browser;
try {
  await server.listen();
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route("**/api/maijie-mall/roles/assignments**", route => route.fulfill({
    contentType: "application/json",
    body: JSON.stringify({ success: true, data: route.request().url().endsWith("/directory")
      ? { departments: [], employees: [], orgRevision: 1 }
      : { roles: [{ code: "reviewer", name: "审核人" }], items: [], revision: 1 } }),
  }));
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__backdrop-regression`);
  for (const type of ["Dialog", "Drawer", "MessageBox", "Workbench", "Roles"]) {
    await page.getByRole("button", { name: `打开 ${type}`, exact: true }).click();
    if (type === "Roles") await page.getByRole("button", { name: "添加", exact: true }).first().click();
    const panel = type === "Workbench" ? page.locator(".opportunity-workbench-drawer")
      : type === "Roles" ? page.getByRole("dialog").filter({ hasText: "添加部门" })
        : page.getByRole("dialog", { name: `${type} 回归`, exact: true });
    await panel.waitFor({ state: "visible" });
    // ElementPlus assigns dialog semantics to its mask for Dialog/MessageBox.
    const surface = ["Drawer", "Workbench", "Roles"].includes(type) ? panel : panel.locator(type === "MessageBox" ? ".el-message-box" : ".el-dialog");
    // Playwright waits for the entrance animation to settle before clicking content.
    await surface.click({ position: { x: 30, y: 60 } });
    const box = await surface.boundingBox();
    const content = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    const mask = { x: 10, y: 10 };
    for (const [from, to, name] of [[content, mask, "内容按下移到遮罩"], [mask, content, "遮罩按下移到内容"]]) {
      await page.mouse.move(from.x, from.y);
      await page.mouse.down();
      await page.mouse.move(to.x, to.y, { steps: 5 });
      await page.mouse.up();
      await page.waitForTimeout(350);
      assert.equal(await panel.isVisible(), true, `${type}: ${name}不应关闭`);
    }
    await page.mouse.move(mask.x, mask.y);
    await page.mouse.down();
    assert.equal(await panel.isVisible(), true, `${type}: 按下遮罩时不得提前关闭`);
    await page.mouse.up();
    await panel.waitFor({ state: "hidden" });
    console.log(`${type}: 跨区域拖动保留，完整遮罩点击关闭`);
  }
  await page.getByRole("button", { name: "打开 Guarded", exact: true }).click();
  const guarded = page.getByRole("dialog", { name: "Guarded 回归", exact: true });
  await guarded.waitFor({ state: "visible" });
  await page.mouse.click(10, 10);
  assert.equal(await guarded.isVisible(), true, "禁用遮罩关闭的弹窗必须保留原行为");
  await page.keyboard.press("Escape");
  await guarded.waitFor({ state: "hidden" });

  await page.getByRole("button", { name: "打开预览层级", exact: true }).click();
  const productDrawer = page.getByRole("dialog", { name: "方案商品详情", exact: true });
  await productDrawer.waitFor({ state: "visible" });
  await productDrawer.getByRole("button", { name: "打开 PDF 预览", exact: true }).click();
  const archivePreview = page.getByTestId("archive-asset-preview-dialog");
  await archivePreview.waitFor({ state: "visible" });
  const layerOrder = await page.evaluate(() => {
    const previewLayer = document.querySelector('.archive-preview-layer');
    const drawer = [...document.querySelectorAll('[role="dialog"]')]
      .find(element => element.getAttribute('aria-label') === '方案商品详情');
    const drawerLayer = drawer?.closest('.el-overlay');
    return {
      preview: Number(getComputedStyle(previewLayer).zIndex),
      drawer: Number(getComputedStyle(drawerLayer).zIndex),
    };
  });
  assert.ok(layerOrder.preview > layerOrder.drawer, `PDF 预览层级 ${layerOrder.preview} 必须高于方案商品抽屉 ${layerOrder.drawer}`);
  await archivePreview.getByRole("button", { name: "关闭预览", exact: true }).click();
  await archivePreview.waitFor({ state: "hidden" });
  assert.deepEqual(errors, []);
  console.log("禁用遮罩关闭、Escape 显式关闭、PDF 顶层预览通过；无浏览器异常。");
} finally {
  await browser?.close();
  await server.close();
}
