import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { build as bundle } from 'esbuild';
import { chromium } from 'playwright';
import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from './browser-test-helpers.mjs';
import { installProductionOrderMocks, smokeData, SMOKE_CUSTOMER, SMOKE_PRODUCT } from './production-order-smoke-mocks.mjs';

// Real Portal and order frontends with isolated API data. The Mall fixture uses
// Vue Router and the real public navigation bridge, with a minimal page component.
// No business writes escape.
const portalBase = process.env.PORTAL_TEST_BASE_URL || 'http://127.0.0.1:22000/';
const orderBase = process.env.BROWSER_BASE_URL || 'http://127.0.0.1:22007/production-order-new/';
const mallBase = process.env.MALL_TEST_BASE_URL;
const origin = new URL(portalBase).origin;
const evidenceDir = process.env.STAGE_SCREENSHOT_DIR;
const linkedPath = '/maijie-mall/#/opportunity/391/solution/72';
const solutionPath = `/api/production-order-new/crm-parity/opportunities/${smokeData.crmProject.id}/solution-products`;
const action = '[data-ai-action="contract-products.solution.open"]';
const reports = [];
const browser = await chromium.launch({ headless: true, args: ['--no-sandbox'], ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}) });
const clone = value => structuredClone(value);
const json = (route, body) => route.fulfill({ contentType: 'application/json', body: JSON.stringify(body) });
const mallFixture = await bundle({
  stdin: {
    resolveDir: fileURLToPath(new URL('../../../maijie-mall/frontend/', import.meta.url)),
    contents: `
      import { createApp, h } from 'vue';
      import { createRouter, createWebHashHistory, RouterView } from 'vue-router';
      import { installPortalNavigation } from './src/router/portal-navigation.js';
      const Page = { render: () => h('h1', '商城方案窗口') };
      const router = createRouter({ history: createWebHashHistory(), routes: [
        { path: '/', redirect: '/mall' },
        { path: '/mall', component: Page },
        { path: '/opportunity/:id/solution/:solutionId?', component: Page },
      ] });
      installPortalNavigation(router);
      createApp({ render: () => h(RouterView) }).use(router).mount('#app');
      window.__retained = 17;
    `,
  },
  bundle: true, write: false, format: 'esm',
  define: {
    'process.env.NODE_ENV': '"production"',
    __VUE_OPTIONS_API__: 'true', __VUE_PROD_DEVTOOLS__: 'false',
    __VUE_PROD_HYDRATION_MISMATCH_DETAILS__: 'false',
  },
});

function fixture(linked) {
  const company = clone(smokeData.crmCompanyEntityA);
  const line = { id: 'SOLUTION-NAV-LINE', productId: SMOKE_PRODUCT.id, productName: '方案窗口联调产品', kingdeeCode: 'NAV-001', specModel: 'NAV-MODEL', brandModel: '迈杰', unit: '台', quantity: 2, salePrice: 120, taxRate: 13, remark: '当前订单产品' };
  return {
    ...clone(smokeData.crmContract), id: 'SOLUTION-WORKSPACE-ORDER', contractId: 'SOLUTION-WORKSPACE-ORDER', name: '方案窗口联调验收', projectName: '方案窗口联调验收',
    opportunityId: linked ? smokeData.crmProject.id : '', opportunityName: linked ? smokeData.crmProject.name : '', bindOpportunity: linked,
    ownerUserId: TEST_PLATFORM_SESSION.userId, owner: TEST_PLATFORM_SESSION.name, businessUserId: TEST_PLATFORM_SESSION.userId, businessUserName: TEST_PLATFORM_SESSION.name,
    buyerName: SMOKE_CUSTOMER.fullName, customerId: SMOKE_CUSTOMER.id, customerName: SMOKE_CUSTOMER.name, customerBusinessInfo: clone(SMOKE_CUSTOMER),
    sellerName: company.companyName, companyEntityId: String(company.id), companyBusinessInfo: company,
    canEdit: true, canEnterOrder: true, canEditApplication: true, canVerifyOrderReview: true,
    contractLocked: false, orderReviewVerified: false, orderLifecycle: 'preorder', updatedAt: 'solution-workspace-1',
    contractType: '标准合同', contractNo: '', contractAmount: 240, productLines: [line], splitProductLines: [], auxiliaryExpenses: [],
    contractDetails: { productLines: [line], projectInfo: { ...clone(smokeData.crmProject), customerId: SMOKE_CUSTOMER.id, customerName: SMOKE_CUSTOMER.name }, buyerType: '终端用户', buyerSourceId: SMOKE_CUSTOMER.id, buyerName: SMOKE_CUSTOMER.fullName, buyerBusinessInfo: clone(SMOKE_CUSTOMER), sellerBusinessInfo: company, payment: { mode: 'manual', manualTerm: '发货前付清。' }, delivery: { leadTimeText: '发货日期：客户进行预付款后25天内完成发货。', address: '杭州市测试路1号' } },
  };
}

try {
  if (evidenceDir) await mkdir(evidenceDir, { recursive: true });
  for (const [channel, width, linked, transport = 'both'] of [['event', 1440, true], ['message', 1024, true], ['event', 1440, false], ['message', 1024, false], ['event', 1440, true, 'direct'], ['message', 1024, true, 'message']]) {
    const name = `${channel}-${width}-${linked ? 'linked' : 'unlinked'}-${transport}`;
    if (process.env.WORKSPACE_TRANSPORT_FILTER && transport !== process.env.WORKSPACE_TRANSPORT_FILTER) continue;
    const context = await browser.newContext({ viewport: { width, height: width === 1440 ? 900 : 768 }, serviceWorkers: 'block' });
    const page = await context.newPage();
    const failures = [], blocked = [], mutations = [], unexpectedOpens = [], previewTransportWarnings = [];
    page.setDefaultTimeout(12000);
    page.on('pageerror', error => {
      if (error.message === 'WebSocket closed without opened.') previewTransportWarnings.push(error.message);
      else failures.push(error.message);
    });
    page.on('console', message => {
      if (message.type() !== 'error') return;
      if (/WebSocket|\[vite\] failed to connect to websocket/.test(message.text())) previewTransportWarnings.push(message.text());
      else failures.push(message.text());
    });
    await context.exposeBinding('__unexpectedOpen', (_source, args) => unexpectedOpens.push(args));
    await context.addInitScript(() => { window.open = (...args) => { window.__unexpectedOpen(args.map(String)); return null; }; });
    await context.addInitScript(transport => {
      if (transport === 'direct') window.addEventListener('message', event => {
        if (event.data?.type?.startsWith('mj.portal.mall.')) event.stopImmediatePropagation();
      }, true);
      if (transport === 'message') window.addEventListener('mj.portal.mall.navigation', event => event.stopImmediatePropagation(), true);
    }, transport);
    await context.route(url => url.origin !== origin, async route => { blocked.push(route.request().url()); await route.abort(); });
    await context.route('**/api/**', async route => {
      blocked.push(route.request().url());
      await route.fulfill({ status: 503, json: { error: 'Unmocked API blocked by workspace integration' } });
    });
    await page.route(url => url.pathname.startsWith('/production-order-new/'), async route => {
      const requested = new URL(route.request().url());
      const upstream = new URL(requested.pathname + requested.search, orderBase);
      await route.fulfill({ response: await route.fetch({ url: upstream.href }) });
    });
    await installProductionOrderMocks(page, { includeWorkspace: false });
    await installPlatformApiMocks(page);
    await page.route('**/__preview/modules', route => json(route, { items: [] }));
    await page.route('**/api/portal/session', route => json(route, TEST_PLATFORM_SESSION));
    await page.route('**/api/portal/modules', route => json(route, { items: [
      { id: 'production-order-new', label: '商务管理系统', icon: 'ClipboardList', path: '/production-order-new/', status: 'active' },
      { id: 'maijie-mall', label: '迈杰商城', icon: 'Store', path: '/maijie-mall/', status: 'active' },
    ] }));
    await page.route('**/api/org/notices/unread', route => json(route, { items: [], total: 0 }));
    await page.route('**/api/feedback/apps/*/suggestions/summary', route => json(route, { items: [], total: 0 }));
    await page.route('**/api/product-archive/product-field-permissions/', route => json(route, { canManage: false, effective: { commodityInfo: 'readonly' } }));
    const record = fixture(linked);
    await page.route(url => url.pathname.startsWith('/api/'), async route => {
      if (['GET', 'HEAD', 'OPTIONS'].includes(route.request().method())) return route.fallback();
      mutations.push(route.request().url());
      return route.fulfill({ status: 503, json: { error: 'Navigation must not save business data' } });
    });
    await page.route('**/api/production-order-new/order-applications', route => json(route, { canApply: true, canEnter: true, capabilities: { applicationFullDraft: true } }));
    await page.route('**/api/production-order-new/order-applications/directory', route => json(route, { sales: [{ userId: TEST_PLATFORM_SESSION.userId, name: TEST_PLATFORM_SESSION.name }], handlers: [{ userId: TEST_PLATFORM_SESSION.userId, name: TEST_PLATFORM_SESSION.name }], capabilities: { orderRoleCandidates: true } }));
    await page.route(url => ['/api/production-order-new/crm-parity/contracts', `/api/production-order-new/crm-parity/contracts/${record.id}`].includes(url.pathname), route => json(route, new URL(route.request().url()).pathname.endsWith(record.id) ? { item: record } : { items: [record], total: 1, totalPages: 1, capabilities: { orderProjectInfo: true, manualContractAmount: true, orderReviewVerification: true } }));
    let target = linkedPath;
    await page.route(url => url.pathname === solutionPath, route => json(route, { ok: true, items: [], projectDetailUrl: target }));
    await page.route('**/api/production-order-new/sales-orders/*/execution', route => json(route, { item: { contracts: [], canManage: false, history: [], completionBlockers: [] } }));
    if (mallBase) {
      await page.route(url => url.pathname.startsWith('/maijie-mall/'), async route => {
        const requested = new URL(route.request().url());
        await route.fulfill({ response: await route.fetch({ url: new URL(requested.pathname + requested.search, mallBase).href }) });
      });
      await page.route('**/api/maijie-mall/**', async route => {
        const request = route.request();
        const endpoint = new URL(request.url()).pathname.replace('/api/maijie-mall', '').replace(/\/$/, '');
        if (!['GET', 'HEAD'].includes(request.method())) {
          mutations.push(request.url());
          return route.fulfill({ status: 405, json: { error: 'Business writes forbidden' } });
        }
        let data;
        if (endpoint === '/auth/me') data = { id: 1, name: '商城联动隔离验收', roles: [], permissions: ['mall.menu', 'opportunity.menu', 'solution.view'] };
        else if (endpoint === '/opportunities/391') data = { id: 391, name: '商城联动隔离项目', order_type: '产品销售', owner_id: 1 };
        else if (endpoint === '/solutions/72') data = { id: 72, name: '真实商城方案验收', opportunity_id: 391, opportunity_name: '商城联动隔离项目', opportunity_order_type: '产品销售', version_no: 0, review_status: 'draft', items: [], classroom_configs: {}, discount: 1 };
        else if (endpoint === '/solutions') data = [];
        else if (endpoint === '/mall-price-preference') data = { price_type: 'market_reference', price_label: '媒体价格' };
        else if (endpoint === '/products' || endpoint === '/products/brand-series') data = { items: [], total: 0 };
        else if (endpoint === '/cart-items') data = { items: [], total_count: 0 };
        else if (endpoint === '/solutions/72/working-draft') data = null;
        else if (endpoint.endsWith('/auxiliary-fees')) data = { revision: 1, auxiliary_fees: { mode: 'manual', items: [] } };
        else if (['/categories', '/mall-categories', '/classroom-types', '/fee-settings', '/opportunities', '/solutions/72/versions', '/solutions/72/logs', '/opportunities/391/solution-auxiliary-fees'].includes(endpoint)) data = [];
        else { blocked.push(request.url()); return route.fulfill({ status: 501, json: { error: 'Undeclared Mall API fixture' } }); }
        return json(route, { success: true, data });
      });
    } else {
      await page.route(url => url.pathname === '/maijie-mall/__workspace-test.js', route => route.fulfill({ contentType: 'text/javascript', body: mallFixture.outputFiles[0].text }));
      await page.route(url => url.pathname === '/maijie-mall/', route => route.fulfill({ contentType: 'text/html', body: '<!doctype html><html><body><div id="app"></div><script type="module" src="/maijie-mall/__workspace-test.js"></script></body></html>' }));
    }
    try {
      await page.goto(portalBase);
      await page.locator('[data-ai-action="portal.category.select.order-management"]').click();
      await page.locator('[data-ai-action="portal.module.open.production-order-new"]').click();
      const orderElement = page.locator('#portal-frame-production-order-new');
      const order = await (await orderElement.elementHandle()).contentFrame();
      await order.getByRole('button', { name: '订单管理', exact: true }).click();
      await order.getByRole('row', { name: `打开订单 ${record.name} 详情`, exact: true }).click();
      const drawer = order.getByRole('dialog', { name: record.name, exact: true });
      const products = drawer.getByRole('group', { name: '合同产品', exact: true });
      if (!linked) {
        await products.getByRole('heading', { name: '合同产品', exact: true }).waitFor();
        assert.equal(await products.locator(action).count(), 0);
        await drawer.getByRole('button', { name: '编辑', exact: true }).click();
        assert.equal(await products.locator(action).count(), 0);
        assert.equal(await page.locator('#portal-frame-maijie-mall').count(), 0);
        reports.push({ name, hiddenWithoutSavedOpportunity: true });
        continue;
      }
      await drawer.getByRole('button', { name: '编辑', exact: true }).click();
      await products.getByRole('textbox', { name: '第 1 行产品名称', exact: true }).fill('保留未保存的订单产品');
      await products.getByRole('spinbutton', { name: '第 1 行数量', exact: true }).fill('7');
      await products.locator(action).scrollIntoViewIfNeeded();
      const sourceUrl = order.url();
      const beforeScroll = await drawer.locator('[data-ai-component="sales-order-detail-stage-body"]').evaluate(element => element.scrollTop);
      await orderElement.evaluate((element, channel) => {
        window.__orderFrame = element;
        window.__openEvents = 0; window.__openMessages = 0;
        element.addEventListener('mj.portal.app.open', event => { window.__openEvents += 1; if (channel === 'message') event.stopPropagation(); });
        window.addEventListener('message', event => { if (event.source === element.contentWindow && event.data?.type === 'mj.portal.app.open') window.__openMessages += 1; });
      }, channel);
      const open = async expectedHash => {
        await products.locator(action).press('Enter');
        await page.waitForFunction(hash => document.getElementById('portal-frame-maijie-mall')?.contentWindow.location.hash === hash, expectedHash);
        await page.getByRole('tab', { name: '迈杰商城', exact: true }).waitFor();
        assert.equal(await page.getByRole('tab', { name: '迈杰商城', exact: true }).getAttribute('aria-selected'), 'true');
        // The URL can change before the Router has mounted and acknowledged
        // navigation. Await the source action's completion before reading state
        // in the retained Mall document.
        await page.waitForFunction(() => !document.getElementById('portal-frame-production-order-new').contentDocument.querySelector('[data-ai-action="contract-products.solution.open"]').disabled);
        assert.deepEqual(await orderElement.evaluate(element => [...element.contentDocument.querySelectorAll('[data-field="productLines"] [role="alert"]')].map(node => node.textContent)), []);
        if (mallBase && expectedHash !== '#/mall') {
          await page.frameLocator('#portal-frame-maijie-mall').locator('.solution-detail').waitFor();
          await page.frameLocator('#portal-frame-maijie-mall').locator('.solution-detail .working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor();
        }
        await page.locator('#portal-frame-maijie-mall').evaluate(element => { element.contentWindow.__retained = (element.contentWindow.__retained || 17) + 1; });
        await page.getByRole('tab', { name: '商务管理系统', exact: true }).click();
        await products.locator(action).waitFor();
        await page.waitForFunction(() => !document.getElementById('portal-frame-production-order-new').contentDocument.querySelector('[data-ai-action="contract-products.solution.open"]').disabled);
        assert.equal(await products.getByRole('alert').count(), 0);
        assert.equal(order.url(), sourceUrl);
        assert.equal(await page.evaluate(() => window.__orderFrame === document.getElementById('portal-frame-production-order-new')), true);
        assert.equal(await products.getByRole('textbox', { name: '第 1 行产品名称', exact: true }).inputValue(), '保留未保存的订单产品');
        assert.equal(await products.getByRole('spinbutton', { name: '第 1 行数量', exact: true }).inputValue(), '7');
        assert.equal(await drawer.locator('[data-ai-component="sales-order-detail-stage-body"]').evaluate(element => element.scrollTop), beforeScroll);
      };
      await open(linked ? '#/opportunity/391/solution/72' : '#/mall');
      await open('#/opportunity/391/solution/72');
      target = '/maijie-mall/';
      await open('#/mall');
      assert.equal(await page.locator('#portal-frame-maijie-mall').evaluate(element => element.contentWindow.__retained), 20, 'repeat opens retain the same Mall document');
      assert.equal(await page.locator('#portal-frame-maijie-mall').count(), 1);
      assert.equal(await page.evaluate(() => window.__openEvents), 3);
      assert.equal(await page.evaluate(() => window.__openMessages), channel === 'message' ? 3 : 0);
      assert.equal(context.pages().length, 1);
      assert.deepEqual(unexpectedOpens, []);
      assert.deepEqual(blocked, []);
      assert.deepEqual(mutations, []);
      assert.deepEqual(failures, []);
      if (evidenceDir) await page.screenshot({ path: `${evidenceDir}/real-workspace-${name}.png` });
      reports.push({ name, realPortalAndOrder: true, realMall: Boolean(mallBase), transport, oneBrowserPage: true, reusedMall: true, preservedOrderDraftAndScroll: true, homepageAcknowledged: true, previewTransportWarnings: previewTransportWarnings.length });
    } catch (error) {
      console.error(JSON.stringify({ name, failures, blocked, mutations, frames: await Promise.all(page.frames().map(async frame => ({ url: frame.url(), text: await frame.locator('body').innerText().catch(() => '') }))) }));
      if (evidenceDir) await page.screenshot({ path: `${evidenceDir}/failed-${name}.png` });
      throw error;
    } finally { await context.close(); }
  }
  console.log(JSON.stringify({ ok: true, reports, realBusinessWrites: 0 }));
} finally { await browser.close(); }
