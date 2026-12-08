import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__board-quantity.js'
const fixture = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import ProductDetail from '/src/pages/ProductDetail.vue'
const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: ProductDetail }] })
await router.push('/'); await router.isReady()
const app = createApp(ProductDetail, {
  productId: window.__productId,
  embedded: true,
  selectionMode: window.__mode,
  initialSnapshot: window.__snapshot,
  onSelectOption: value => { window.__selected = value },
})
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
window.__state = app._instance.setupState
`

function family(name, start, styleLabel, quantityLabel, styleCounts, quantities) {
  const fields = [
    { key: 'size', label: '板面尺寸', options: ['92寸'] },
    { key: 'style', label: styleLabel, options: Object.keys(styleCounts) },
    { key: 'count', label: quantityLabel, options: quantities },
  ].map(field => ({
    ...field, enabled: true, required: true,
    options: field.options.map(label => ({ key: label, label, enabled: true })),
  }))
  const rows = Object.entries(styleCounts).flatMap(([style, counts]) => counts.map(count => ({
    name: `${name}-${style}-${count}`, brand: '迈杰', model: `${style}-${count}`,
    status: 'active', guide_price: 100, category_path: ['自制设备', '教室板书系列产品'],
    commodity_values: { size: '92寸', style, count },
  }))).map((row, index) => ({
    ...row, id: start + index, product_archive_id: start + index,
    commodity: { name, shortName: name, isRepresentative: index === 0 },
  }))
  return rows.map(row => ({
    product: { ...row, commodity_products: rows },
    archive: {
      id: row.id, name: row.name, shortName: row.name, model: row.model, brand: row.brand,
      commodity: row.commodity, commodityValues: row.commodity_values,
      commodityFields: fields.map(field => ({ ...field, valueOptionKey: row.commodity_values[field.key] })),
      parameterRows: [], optionalGroups: [], priceInfo: {},
    },
  }))
}

const products = [
  ...family('大屏配套板', 100, '结构', '板面数量', {
    '左右款': ['1块'], '左中右款': ['2块'], '左中右推拉款': ['3块'],
    // The new style may have no bound product yet; its field rule must still apply.
  }, ['1块', '2块', '3块']),
  ...family('壁挂式书写板', 200, '类型', '板块数量', {
    '投影左右组合款': ['2块'], 'LED左右组合款': ['2块'],
    '投影左中右组合款': ['4块'], 'LED左中右组合款': ['4块'], '常规款': ['2块', '4块', '6块'],
  }, ['2块', '4块', '6块']),
  ...family('立柱式上下推拉书写板', 300, '结构', '板面数量', { '左右款': ['1块', '2块', '3块'] }, ['1块', '2块', '3块']),
]
products[0].archive.commodityFields.find(field => field.key === 'style').options.push({ key: '左右推拉款', label: '左右推拉款', enabled: true })
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-board-quantity-'))
const server = await createServer({ root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null }, plugins: [{
  name: 'board-quantity-fixture', resolveId: id => id === fixtureId ? id : null, load: id => id === fixtureId ? fixture : null,
  configureServer(vite) { vite.middlewares.use((req, res, next) => {
    if (req.url !== '/__board-quantity') return next()
    res.setHeader('Content-Type', 'text/html')
    res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
  }) },
}] })

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open(productId, mode = '', snapshot = null) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
    await page.addInitScript(({ productId, mode, snapshot }) => {
      window.__productId = productId; window.__mode = mode; window.__snapshot = snapshot
    }, { productId, mode, snapshot })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/api/maijie-mall/**', async route => {
      const path = new URL(route.request().url()).pathname
      const id = Number(path.match(/\/(\d+)(?:\/detail)?$/)?.[1])
      const item = products.find(item => item.product.id === id)
      const data = path.includes('/product-archive-products/') ? item?.archive : item?.product
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true, data: data || {}, message: '' }) })
    })
    await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__board-quantity`)
    await page.waitForFunction(() => window.__state?.optionsReady)
    return { page, errors }
  }
  function group(page, label) {
    return page.locator('.option-group').filter({ has: page.getByRole('heading', { name: label, exact: true }) })
  }
  async function assertCounts(page, label, expected, selected) {
    await page.waitForFunction(() => window.__state?.optionsReady)
    const section = group(page, label)
    assert.deepEqual(await section.locator('.option-choice-label').allTextContents(), expected)
    assert.equal(await section.getByRole('button', { name: selected, exact: true }).getAttribute('aria-pressed'), 'true')
  }

  for (const mode of ['', 'solution']) {
    const { page, errors } = await open(100, mode)
    for (const [style, count] of [['左右款', '1块'], ['左中右款', '2块'], ['左中右推拉款', '3块'], ['左右推拉款', '2块'], ['左右款', '1块']]) {
      await group(page, '结构').getByRole('button', { name: style, exact: true }).click()
      await assertCounts(page, '板面数量', [count], count)
      const saved = await page.evaluate(() => window.__state.selectedOptionSnapshot().find(group => group.key === 'count'))
      assert.equal(saved.products[0].label, count)
    }
    if (mode === 'solution') {
      await page.getByRole('button', { name: '完成选配', exact: true }).click()
      await page.waitForFunction(() => window.__selected)
      assert.equal(await page.evaluate(() => window.__selected.snapshot.option_selection.find(group => group.key === 'count').products[0].label), '1块')
    }
    assert.deepEqual(errors, [])
    await page.close()
  }
  const wall = await open(200)
  for (const [style, count] of [['投影左右组合款', '2块'], ['LED左右组合款', '2块'], ['投影左中右组合款', '4块'], ['LED左中右组合款', '4块']]) {
    await group(wall.page, '类型').getByRole('button', { name: style, exact: true }).click()
    await assertCounts(wall.page, '板块数量', [count], count)
  }
  await group(wall.page, '类型').getByRole('button', { name: '常规款', exact: true }).click()
  await assertCounts(wall.page, '板块数量', ['2块', '4块', '6块'], '4块')
  await group(wall.page, '板块数量').getByRole('button', { name: '6块', exact: true }).click()
  await assertCounts(wall.page, '板块数量', ['2块', '4块', '6块'], '6块')
  await group(wall.page, '类型').getByRole('button', { name: '投影左右组合款', exact: true }).click()
  await assertCounts(wall.page, '板块数量', ['2块'], '2块')
  assert.deepEqual(wall.errors, [])
  await wall.page.close()

  const restored = await open(100, 'solution', { option_selection: [{ key: 'style', selected: '左中右推拉款' }, { key: 'count', selected: '1块' }] })
  await assertCounts(restored.page, '板面数量', ['3块'], '3块')
  assert.deepEqual(restored.errors, [])
  await restored.page.close()

  const unrelated = await open(300)
  await assertCounts(unrelated.page, '板面数量', ['1块', '2块', '3块'], '1块')
  assert.deepEqual(unrelated.errors, [])
  await unrelated.page.close()
  console.log('板面数量联动通过：商城与方案入口、全部款式、无对应产品、常规款自由选择、旧选配恢复、提交快照及其它商品。')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
