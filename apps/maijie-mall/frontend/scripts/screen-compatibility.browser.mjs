import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = process.env.MALL_FRONTEND_ROOT || fileURLToPath(new URL('../', import.meta.url))
const output = resolve(process.env.MALL_TEST_OUTPUT || '/tmp/mall-screen-compatibility')
await mkdir(output, { recursive: true })
const fixtureId = '/__screen-compatibility.js'
const fixture = `
import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import * as icons from '@element-plus/icons-vue';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import ProductDetail from '/src/pages/ProductDetail.vue';
const router = createRouter({history:createMemoryHistory(),routes:[{path:'/',component:ProductDetail}]});
await router.push('/'); await router.isReady();
const app = createApp(ProductDetail,{productId:101,embedded:true,selectionMode:'solution',
  initialSnapshot:window.__snapshot,onSelectOption:value=>{window.__result=value}});
for(const [name,icon] of Object.entries(icons)) app.component(name,icon);
app.use(createPinia()).use(router).use(ElementPlus).mount('#app');
window.__state = app._instance.setupState;
`
const makeOption = (id, name, screenRole, screenCount, price = 100) => ({
  productId: id, shortName: name, screenRole, screenCount, quantity: 1,
  priceInfo: { salespersonAuto: price, dealerAuto: price, marketAuto: price },
})
const brackets = [
  makeOption(2001, '手动单屏支架', 'bracket', 1), makeOption(2002, '电动单屏支架', 'bracket', 1),
  makeOption(2003, '手动双屏支架', 'bracket', 2), makeOption(2004, '电动双屏支架', 'bracket', 2),
]
const displays = [
  makeOption(3001, '组合屏（安卓版）', 'display', 2, 500), makeOption(3002, '组合屏（标准版）', 'display', 2, 400),
  makeOption(3003, '21.5寸双电磁电容屏', 'display', 2), makeOption(3004, '21.5寸双电容屏', 'display', 2),
  makeOption(3005, '23.8寸电磁电容屏', 'display', 1, 200), makeOption(3006, '23.8寸电容屏', 'display', 1),
  makeOption(3007, '21.5寸电磁电容屏', 'display', 1), makeOption(3008, '21.5寸电容屏', 'display', 1),
]
const accessories = [...brackets, ...displays]
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-screen-compatibility-'))
const server = await createServer({ root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null }, plugins: [{
  name: 'screen-compatibility-fixture', resolveId: id => id === fixtureId ? id : null, load: id => id === fixtureId ? fixture : null,
  configureServer(vite) { vite.middlewares.use((req, res, next) => {
    if (req.url !== '/__screen-compatibility') return next()
    res.setHeader('Content-Type', 'text/html')
    res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
  }) },
}] })
let browser
try {
  await server.listen()
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open(width, selectionType = 'single', snapshot = null) {
    const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 960 } })
    const errors = []
    const requests = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
    page.on('requestfailed', request => errors.push(`${request.url()} ${request.failure()?.errorText}`))
    page.on('response', response => { if (response.status() >= 400) errors.push(`${response.status()} ${response.url()}`) })
    await page.addInitScript(value => { window.__snapshot = value }, snapshot)
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const url = new URL(route.request().url())
      const path = url.pathname
      if (!path.startsWith('/api/')) return route.continue()
      requests.push(path)
      let data = {}
      if (path.includes('/product-archive-products/')) {
        const id = Number(path.match(/product-archive-products\/(\d+)/)?.[1])
        data = { id, shortName: '讲台', optionalGroups: id === 1001 ? [
          { id: 1, name: '支架', selectionType: 'single', required: false, items: brackets },
          { id: 2, name: '显示屏', selectionType, required: false, items: displays },
        ] : [], parameterRows: [] }
      } else if (path.endsWith('/products')) {
        const id = Number(url.searchParams.get('product_archive_id'))
        const option = accessories.find(row => row.productId === id)
        data = { items: option ? [{ id, product_archive_id: id, name: option.shortName,
          guide_price: option.priceInfo.dealerAuto, salesperson_price: option.priceInfo.salespersonAuto,
          status: 'active' }] : [] }
      } else if (path.match(/\/products\/101$/)) {
        data = { id: 101, product_archive_id: 1001, name: '讲台', status: 'active', guide_price: 1000, unit: '台' }
      }
      await route.fulfill({ json: { success: true, data } })
    })
    await page.goto(origin + '/__screen-compatibility')
    try {
      await page.waitForFunction(() => window.__state?.optionsReady)
    } catch (error) {
      console.log(JSON.stringify({ errors, requests, text: await page.locator('body').innerText() }))
      throw error
    }
    return { page, errors }
  }
  const group = (page, label) => page.locator('.option-group').filter({ has: page.getByRole('heading', { name: label, exact: true }) })
  const option = (page, label, name) => group(page, label).getByRole('button', { name, exact: false })
  for (const width of [1440, 1024, 390]) {
    const { page, errors } = await open(width)
    assert.equal(await group(page, '显示屏').getByRole('button').count(), 8)
    await option(page, '支架', '手动单屏支架').click()
    assert.equal(await group(page, '显示屏').getByRole('button').count(), 4)
    assert.equal(await option(page, '显示屏', '组合屏').count(), 0)
    await option(page, '显示屏', '23.8寸电磁电容屏').click()
    await option(page, '支架', '电动单屏支架').click()
    assert.equal(await option(page, '显示屏', '23.8寸电磁电容屏').getAttribute('aria-pressed'), 'true')
    await option(page, '支架', '手动双屏支架').click()
    assert.equal(await group(page, '显示屏').getByRole('button').count(), 4)
    assert.equal(await option(page, '显示屏', '23.8寸电磁电容屏').count(), 0)
    assert.equal(await page.evaluate(() => window.__state.selectedOptions['archive-optional-group-2']), '')
    assert.equal(await page.evaluate(() => window.__state.selectedOptionDelta), 100)
    await option(page, '显示屏', '组合屏（安卓版）').click()
    await page.getByRole('button', { name: '完成选配', exact: false }).click()
    await page.waitForFunction(() => window.__result)
    const result = await page.evaluate(() => window.__result)
    assert.equal(result.snapshot.option_price_delta, 600)
    assert.deepEqual(result.snapshot.option_selection.find(row => row.label === '显示屏').products.map(row => row.product_id), [3001])
    // Toggling the optional bracket off restores all displays and keeps a valid selection.
    await option(page, '支架', '手动双屏支架').click()
    assert.equal(await group(page, '显示屏').getByRole('button').count(), 8)
    assert.equal(await option(page, '显示屏', '组合屏（安卓版）').getAttribute('aria-pressed'), 'true')
    await option(page, '支架', '电动双屏支架').click()
    await group(page, '支架').scrollIntoViewIfNeeded()
    await page.screenshot({ path: join(output, `screen-${width}.png`), animations: 'disabled' })
    assert.deepEqual(errors, [])
    await page.close()
    console.log(`${width}px 单双屏筛选、切换、金额及方案快照通过`)
  }
  const restored = await open(1440, 'multiple', { option_selection: [
    { key: 'archive-optional-group-1', selected: 'archive-optional-group-1-product-2003-2' },
    { key: 'archive-optional-group-2', selected: ['archive-optional-group-2-product-3005-4', 'archive-optional-group-2-product-3001-0'] },
  ] })
  assert.deepEqual(await restored.page.evaluate(() => window.__state.selectedOptions['archive-optional-group-2']), ['archive-optional-group-2-product-3001-0'])
  await option(restored.page, '显示屏', '组合屏（标准版）').click()
  await option(restored.page, '支架', '手动单屏支架').click()
  assert.deepEqual(await restored.page.evaluate(() => window.__state.selectedOptions['archive-optional-group-2']), [])
  assert.deepEqual(restored.errors, [])
  await restored.page.close()
  console.log('旧方案恢复、多选显示屏清理通过；全部 API 均为隔离 mock')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
