import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__solution-template-detail-import.js'
const fixture = `
import { createApp, h } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createMemoryHistory, RouterView } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import SolutionDetail from '/src/pages/SolutionDetail.vue';
import { useAuthStore } from '/src/stores/auth.js';
import api from '/src/api/index.js';

const basePayload = {
  name: '培训方案模板', remark: '', items: [], extraClassrooms: [],
  roomDiscounts: {}, roomCounts: {}, roomNumbers: {},
  proposalDiscountPercent: 100, quoteTargets: {}, quoteUnits: [], auxiliaryFees: {},
  importSource: '', importedAt: '',
};
api.get = async path => {
  if (path === '/solution-templates/7') return { data: {
    id: 7, name: '培训方案模板', scope: 'company', business_type: 'product', attachment_scope: 'template',
    can_edit: window.__editable, payload: basePayload,
  } };
  if (path === '/solution-templates/7/working-draft') return { data: null };
  throw Error('Unexpected GET: ' + path);
};
api.post = async (path, body) => {
  if (path !== '/solution-templates/7/import' || body.get('file')?.name !== 'updated.xlsx')
    throw Error('Unexpected import request: ' + path);
  if (!window.__retryImport) throw Error('Excel 格式不正确');
  const imported = { data: { payload: {
    ...basePayload, importSource: 'updated.xlsx', importedAt: '2026-09-21T00:00:00+00:00',
    items: [{ id: 'import-temp', product_id: null, product_name: '导入临时设备', quantity: 1,
      a1_unit_price: 100, dealer_unit_price: 500, actual_factory_unit_price: 689.3,
      snapshot_json: { name: '导入临时设备', model: 'TEMP-IMPORT', unit: '台', temp_product_id: 777,
        import_source: 'excel', import_match_status: 'temporary', import_unmatched: false,
        _excel_import: { matched: true, auto_temp_product: true, provided_fields: ['actual'] } } },
      ...[3378.7, 0].map((quote, index) => ({
        id: 'import-product-' + index, product_id: 81 + index,
        product_name: index ? '零报价设备' : '匹配正式设备', quantity: 2,
        a1_unit_price: 1000, dealer_unit_price: 7000, actual_factory_unit_price: quote,
        snapshot_json: { name: index ? '零报价设备' : '匹配正式设备', model: 'CAT-' + index, unit: '台',
          salesperson_price: 6700, a1_price: 1000, dealer_price: 7000,
          import_source: 'excel', import_match_status: 'matched', import_unmatched: false,
          _excel_import: { matched: true, catalogue_price_source: 'product_archive', provided_fields: ['actual'] } },
      })),
    ],
  }, unmatched_count: 0, ambiguous_count: 0, parameter_unmatched_count: 0,
     name_matched_count: 2, model_matched_count: 1, temp_reused_count: 1, temp_created_count: 3 } };
  window.__savedDraftPayload = imported.data.payload;
  return imported;
};
api.put = async (path, payload) => {
  if (path === '/solution-templates/7/working-draft') {
    window.__savedDraftPayload = payload;
    return { data: { updated_at: new Date().toISOString() } };
  }
  if (path === '/solution-templates/7') {
    window.__savedTemplatePayload = payload.payload;
    return { data: { id: 7, name: payload.name, can_edit: true, payload: payload.payload } };
  }
  throw Error('Unexpected PUT: ' + path);
};
const router = createRouter({ history: createMemoryHistory(), routes: [
  { path: '/solution-templates/:templateId/edit', component: SolutionDetail },
  { path: '/solution-templates', component: { render: () => h('p', '模板列表') } },
] });
const pinia = createPinia();
const store = useAuthStore(pinia);
store.user = { can_use_system_admin: true, roles: ['admin'], permissions: ['*'] };
router.push('/solution-templates/7/edit?tab=company');
await router.isReady();
createApp({ render: () => h('div', { class: 'module-route-drawer' }, h(RouterView)) })
  .use(ElementPlus).use(pinia).use(router).mount('#app');
`
const server = await createServer({
  root,
  base: '/',
  server: { host: '127.0.0.1', port: 0 },
  plugins: [{
    name: 'solution-template-detail-import-fixture',
    resolveId(id) { if (id === fixtureId) return id },
    load(id) { if (id === fixtureId) return fixture },
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__solution-template-detail-import') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__solution-template-detail-import`
  for (const width of [1440, 1024, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 844 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.addInitScript(() => { window.__editable = true })
    await page.goto(url)
    try { await page.getByText('培训方案模板').first().waitFor() }
    catch (error) {
      console.error({ width, errors, body: await page.locator('body').innerText() })
      throw error
    }
    assert.ok(await page.getByRole('button', { name: '导入 Excel' }).count(),
      `缺少导入入口；页面：${await page.locator('body').innerText()}；错误：${errors.join('; ')}`)
    await page.getByRole('button', { name: '导入 Excel' }).click()
    const dialog = page.getByRole('dialog', { name: '导入模板 Excel' })
    if (width >= 768) {
      await dialog.getByText('仍无法唯一匹配的设备自动创建为临时产品并加入清单', { exact: false }).waitFor()
      await dialog.getByText('业务员报价优先采用 Excel，未填写时使用库中默认价', { exact: false }).waitFor()
    }
    await dialog.getByText('已保存的模板不会改变，保存模板后生效。', { exact: false }).waitFor()
    assert.ok(await dialog.evaluate(node => node.getBoundingClientRect().right <= window.innerWidth + 1))
    const downloadedTypes = []
    await page.route('**/api/maijie-mall/solutions/import-template?*', async route => {
      downloadedTypes.push(new URL(route.request().url()).searchParams.get('business_type'))
      await route.fulfill({ status: 200, contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', body: 'template' })
    })
    await dialog.getByRole('button', { name: '下载模板' }).click()
    await page.waitForFunction(() => document.querySelector('.el-message--success')?.textContent?.includes('Excel 模板已下载'))
    assert.deepEqual(downloadedTypes, ['product'])
    await dialog.locator('input[type="file"]').setInputFiles({
      name: 'updated.xlsx',
      mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      buffer: Buffer.from('fixture'),
    })
    await dialog.getByRole('button', { name: '取消' }).click()
    const warning = page.getByRole('dialog', { name: '放弃未提交内容？' })
    await warning.waitFor({ state: 'visible' })
    await warning.getByRole('button', { name: '继续编辑' }).click()
    await dialog.getByRole('button', { name: '覆盖并导入' }).click()
    await page.getByText('Excel 格式不正确').waitFor()
    assert.ok(await dialog.getByText('updated.xlsx').isVisible())
    await page.evaluate(() => { window.__retryImport = true })
    await dialog.getByRole('button', { name: '覆盖并导入' }).click()
    await dialog.waitFor({ state: 'hidden' })
    await page.getByRole('button', { name: '临时产品', exact: true }).waitFor()
    if (width >= 768) {
      await page.getByText('Excel 已覆盖当前模板，其中名称匹配 2 项，型号匹配 1 项，复用临时产品 1 项，新增临时产品 3 个', { exact: true }).waitFor()
      await page.getByRole('button', { name: '逐项设置字段显示', exact: true }).click()
      await page.locator('.column-visibility-popover:visible').getByRole('button', { name: /业务员报价/ }).click()
      await page.getByRole('button', { name: '逐项设置字段显示', exact: true }).click()
      const quoteHeader = page.locator('th').filter({ has: page.getByText('业务员报价', { exact: true }) }).first()
      await quoteHeader.waitFor()
      const quoteColumn = await quoteHeader.evaluate(node => [...node.parentNode.children].indexOf(node))
      for (const [name, price, display] of [['匹配正式设备', 3378.7, '¥3,378.70'], ['零报价设备', 0, '¥0.00']]) {
        const cell = page.getByRole('row').filter({ hasText: name }).first().locator('td').nth(quoteColumn)
        if (await cell.locator('input').count()) {
          assert.equal(Number(await cell.locator('input').inputValue()), price)
        } else {
          assert.equal((await cell.innerText()).trim(), display)
        }
      }
    }
    if (process.env.SCREENSHOT_DIR) {
      await mkdir(process.env.SCREENSHOT_DIR, { recursive: true })
      await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `template-import-result-${width}.png`), fullPage: true })
    }
    await page.getByRole('button', { name: '保存模板' }).click()
    await page.waitForFunction(() => Boolean(window.__savedTemplatePayload))
    const saved = await page.evaluate(() => ({ draft: window.__savedDraftPayload, template: window.__savedTemplatePayload }))
    assert.equal(saved.draft.importSource, 'updated.xlsx')
    assert.equal(saved.template.importSource, 'updated.xlsx')
    assert.equal(saved.template.importedAt, '2026-09-21T00:00:00+00:00')
    assert.equal(saved.template.items[0].snapshot_json.temp_product_id, 777)
    assert.equal(saved.template.items[0].snapshot_json.import_unmatched, false)
    assert.deepEqual(saved.draft.items.map(row => row.actual_factory_unit_price), [689.3, 3378.7, 0])
    assert.deepEqual(saved.template.items.map(row => row.actual_factory_unit_price), [689.3, 3378.7, 0])
    assert.equal(saved.template.items[1].snapshot_json.salesperson_price, 6700)
    assert.deepEqual(errors, [], `页面运行错误：${errors.join('; ')}`)
    await page.close()
  }

  const viewer = await browser.newPage({ viewport: { width: 390, height: 844 } })
  await viewer.addInitScript(() => { window.__editable = false })
  await viewer.goto(url)
  await viewer.getByText('培训方案模板').first().waitFor()
  assert.equal(await viewer.getByRole('button', { name: '导入 Excel' }).count(), 0)
  await viewer.close()
  console.log('模板详情 Excel 导入：桌面/手机权限、下载、未保存提醒、失败重试、Excel 报价及零价显示、工作草稿与保存通过。')
} finally {
  await browser?.close()
  await server.close()
}
