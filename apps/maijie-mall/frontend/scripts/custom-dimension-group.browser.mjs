import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const output = process.env.MALL_TEST_OUTPUT || '/tmp/mall-custom-dimension-group'
await mkdir(output, { recursive: true })
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-custom-dimension-'))
const fixtureId = '/__custom-dimension.js'
const fixture = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import ProductDetail from '/src/pages/ProductDetail.vue'
const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: ProductDetail }] })
await router.push('/'); await router.isReady()
const app = createApp(ProductDetail, {
  productId: 101, embedded: true, ...window.__props,
  onSelectOption: value => { window.__submitted = value },
  onUpdateOption: value => { window.__submitted = value },
})
for (const [name, icon] of Object.entries(icons)) app.component(name, icon)
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
`
const server = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({
  root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'custom-dimension-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req, res, next) => {
      if (req.url !== '/__custom-dimension') return next()
      res.setHeader('Content-Type', 'text/html')
      res.end('<div id="app" style="overflow: auto"></div><script type="module" src="' + fixtureId + '"></script>')
    }) },
  }],
})

function productFixture(scenario = 'mixed') {
  const field = (key, label, labels) => ({
    key, label, enabled: true, required: true,
    options: labels.map(label => ({ key: label, label, enabled: true })),
  })
  const fields = [
    field('size', '板面尺寸', scenario === 'customOnly' ? ['定制尺寸'] : scenario === 'ordinary' ? ['92寸', '98寸'] : ['92寸', '98寸', '定制尺寸']),
    field('style', '类型', ['常规款']),
    field('count', '板面数量', ['4块']),
    field('core', '芯材', ['铝蜂窝']),
    field('surface', '板面工艺', ['烤漆']),
    field('color', '板面颜色', ['墨绿']),
  ]
  if (scenario === 'multi') fields.push(field('cabinet', '机柜尺寸', ['标准柜', '定制尺寸']))
  const values = Object.fromEntries(fields.map(field => [field.key, field.options[0].key]))
  const image = 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><rect width="800" height="600" fill="#f8fafc"/><rect x="65" y="138" width="670" height="324" rx="4" fill="#cbd5e1"/><rect x="77" y="150" width="646" height="300" fill="#1c4c41"/><path d="M400 150v300" stroke="#94a3b8" stroke-width="5"/></svg>')
  const rows = [101, 102].map((id, index) => ({
    id, product_archive_id: id, name: `壁挂式书写板 ${index ? '98寸' : '92寸'}`,
    full_name: '壁挂式书写板', short_name: '壁挂式书写板', model: `MJ-BOARD-${index + 1}`,
    brand: '迈杰', unit: '套', image_url: image, status: 'active', guide_price: 100, display_price: 100,
    category_path: ['自制设备', '教室板书系列产品'],
    commodity_values: { ...values, size: scenario === 'customOnly' ? '定制尺寸' : index ? '98寸' : '92寸' },
    commodity: { name: '壁挂式书写板', shortName: '壁挂式书写板', isRepresentative: index === 0 },
  }))
  return rows.map(row => ({
    product: {
      ...row, commodity_products: rows,
      option_groups: [{ key: 'accessory', label: '配件', multiple: true, options: [{ key: 'tray', label: '笔托', delta: 10, selected: true }] }],
    },
    archive: {
      id: row.id, name: row.name, shortName: row.name, model: row.model, brand: row.brand,
      commodity: row.commodity, commodityValues: row.commodity_values,
      commodityFields: fields.map(field => ({ ...field, valueOptionKey: row.commodity_values[field.key] })),
      parameterRows: [], optionalGroups: [], priceInfo: {},
    },
  }))
}

let browser
const results = []
try {
  await server?.listen()
  const origin = process.env.MALL_FRONTEND_ORIGIN || `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open({ width = 1440, height = 960, scenario = 'mixed', props = {} } = {}) {
    const context = await browser.newContext({ viewport: { width, height } })
    await context.addInitScript(({ props, origin }) => {
      window.__props = props
      const NativeWebSocket = window.WebSocket
      window.WebSocket = class extends NativeWebSocket {
        constructor(url, protocols) {
          const socket = new URL(url, location.href)
          if (socket.pathname.includes('/__preview/ws/maijie-mall')) {
            const target = new URL(origin)
            socket.host = target.host; socket.protocol = target.protocol === 'https:' ? 'wss:' : 'ws:'
          }
          super(socket.href, ...(protocols === undefined ? [] : [protocols]))
        }
      }
    }, { props, origin })
    const page = await context.newPage()
    page.setDefaultTimeout(15000)
    const errors = [], writes = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => { if (message.type() === 'error') console.error('console:', message.text()) })
    page.on('requestfailed', request => console.error('requestfailed:', request.url(), request.failure()?.errorText))
    // Every API request is intercepted. No production business data is read or written.
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname
      if (!path.startsWith('/api/')) return route.continue()
      if (path === '/api/auth/session/validate') return route.fulfill({ json: { userId: 'isolated', name: '隔离验收', sessionId: 'isolated', canUseSystemAdmin: true } })
      const endpoint = path.replace('/api/maijie-mall', '')
      const products = productFixture(scenario)
      const id = Number(endpoint.match(/\/(\d+)(?:\/detail)?$/)?.[1])
      const item = products.find(item => item.product.id === id)
      let data = { items: [], total: 0 }
      if (endpoint === '/auth/me') data = { id: 1, name: '隔离验收', roles: ['admin'], permissions: ['*'] }
      else if (endpoint.startsWith('/product-archive-products/')) data = item?.archive || {}
      else if (endpoint.startsWith('/products/')) data = item?.product || {}
      if (request.method() !== 'GET') { writes.push({ path: endpoint, method: request.method(), body: request.postDataJSON() }); data = { id: 501 } }
      await route.fulfill({ json: { success: true, data, message: '' } })
    })
    await page.goto(`${origin}${server ? '/__custom-dimension' : '/maijie-mall/#/product/101'}`)
    await page.locator('.option-panel[aria-label="商品选项"]').waitFor().catch(async error => {
      console.error(JSON.stringify({ errors, url: page.url(), html: await page.content() }))
      await page.screenshot({ path: join(output, 'failure.png') })
      throw error
    })
    return { page, context, errors, writes }
  }
  function group(page, label) {
    return page.locator('.option-group').filter({ has: page.getByRole('heading', { name: label, exact: true }) })
  }
  async function assertLayout(page) {
    const headings = await page.locator('.option-group-head h2').allTextContents()
    assert.equal(headings.at(-1), '定制')
    assert.equal(headings.filter(label => label === '定制').length, 1)
    assert.deepEqual(await group(page, '板面尺寸').locator('.option-choice-label').allTextContents(), ['92寸', '98寸'])
    assert.equal(await group(page, '配件').getByRole('button', { name: /笔托/ }).count(), 1)
    assert.equal(await group(page, '定制').getByRole('button', { name: '定制尺寸', exact: true }).count(), 1)
    const styles = await page.locator('.option-group-head h2').evaluateAll(nodes => nodes.map(node => {
      const style = getComputedStyle(node)
      return [style.fontSize, style.fontWeight, style.color, style.lineHeight, style.margin]
    }))
    assert.deepEqual(styles.at(-1), styles[0])
    const layout = await page.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth, overflow: [...document.querySelectorAll('body *')].filter(node => node.getBoundingClientRect().right > innerWidth + 1).slice(0, 12).map(node => ({ tag: node.tagName, class: node.className, right: node.getBoundingClientRect().right })) }))
    if (layout.scrollWidth > layout.width) await page.screenshot({ path: join(output, 'overflow.png') })
    assert.ok(layout.scrollWidth <= layout.width, JSON.stringify(layout))
  }
  async function selectCustom(page) {
    await group(page, '定制').getByRole('button', { name: '定制尺寸', exact: true }).click()
    await page.getByRole('textbox', { name: '板面尺寸长，单位毫米', exact: true }).waitFor()
    assert.equal(await page.getByRole('textbox', { name: '板面尺寸厚，单位毫米', exact: true }).inputValue(), '15')
  }
  async function fillDimensions(page) {
    await page.getByRole('textbox', { name: '板面尺寸长，单位毫米', exact: true }).fill('2400')
    await page.getByRole('textbox', { name: '板面尺寸高，单位毫米', exact: true }).fill('1200')
  }
  function assertSnapshot(snapshot) {
    const size = snapshot.option_selection.find(group => group.key === 'size')
    assert.equal(size.label, '板面尺寸')
    assert.equal(size.selected, '定制尺寸')
    assert.equal(size.products[0].label, '2400 × 1200 × 15 mm')
    assert.equal(snapshot.custom_option_inputs.size, '2400 × 1200 × 15 mm')
    assert.equal(snapshot.custom_option_product, true)
    assert.equal(snapshot.custom_option_source_product_id, 101)
    assert.equal(snapshot.option_price_delta, 10)
    assert.equal(snapshot.option_selection.find(group => group.key === 'accessory').selected[0], 'tray')
    assert.equal(snapshot.option_selection.some(group => group.label === '定制' || group.key === 'custom-dimensions'), false)
  }
  async function close(test) {
    assert.deepEqual(test.errors, [])
    await test.context.close()
  }

  for (const [width, height] of [[1440, 960], [1920, 1080], [1024, 768], [390, 844]]) {
    const test = await open({ width, height })
    await assertLayout(test.page)
    await selectCustom(test.page)
    await fillDimensions(test.page)
    await group(test.page, '定制').scrollIntoViewIfNeeded()
    assert.equal(await group(test.page, '定制').getByRole('textbox').count(), 3)
    const bounds = await group(test.page, '定制').getByRole('textbox').evaluateAll(nodes => nodes.map(node => {
      const r = node.getBoundingClientRect(); return { x: r.x, right: r.right }
    }))
    assert.ok(bounds.every(rect => rect.x >= 0 && rect.right <= width), JSON.stringify(bounds))
    await test.page.screenshot({ path: join(output, `${server ? 'isolated' : 'preview'}-${width}.png`), animations: 'disabled' })
    if (server) {
      await group(test.page, '板面尺寸').getByRole('button', { name: '92寸', exact: true }).click()
      assert.equal(await group(test.page, '定制').getByRole('textbox').count(), 0)
      assert.equal(await group(test.page, '板面尺寸').getByRole('button', { name: '92寸', exact: true }).getAttribute('aria-pressed'), 'true')
      await selectCustom(test.page)
      assert.equal(await test.page.getByRole('textbox', { name: '板面尺寸长，单位毫米', exact: true }).inputValue(), '2400')
    }
    await close(test)
    results.push({ scenario: server ? 'responsive-layout-and-toggle' : 'unified-preview', width, height, passed: true })
  }

  if (server) {
    let savedSnapshot
    for (const props of [{}, { selectionMode: 'solution' }]) {
      const test = await open({ props })
      await selectCustom(test.page)
      await test.page.locator('.btn-add').click()
      await test.page.getByText('请完整填写板面尺寸的长、高、厚', { exact: true }).waitFor()
      assert.equal(test.writes.length, 0)
      assert.equal(await test.page.evaluate(() => Boolean(window.__submitted)), false)
      await fillDimensions(test.page)
      await test.page.locator('.qty-input input').fill('2')
      await test.page.locator('.qty-input input').blur()
      await test.page.locator('.btn-add').click()
      let snapshot
      if (props.selectionMode) {
        await test.page.waitForFunction(() => window.__submitted)
        const submitted = await test.page.evaluate(() => window.__submitted)
        assert.equal(submitted.quantity, 2); assert.equal(submitted.unitPrice, 110)
        snapshot = submitted.snapshot
      } else {
        await test.page.getByText('已加入购物车', { exact: true }).waitFor()
        assert.equal(test.writes[0].path, '/cart-items'); assert.equal(test.writes[0].method, 'POST')
        assert.equal(test.writes[0].body.quantity, 2); assert.equal(test.writes[0].body.unit_price, 110)
        snapshot = test.writes[0].body.snapshot_json
      }
      assertSnapshot(snapshot); savedSnapshot = snapshot
      await close(test)
      results.push({ scenario: props.selectionMode ? 'solution-selection-submit' : 'cart-submit', passed: true })
    }
    for (const props of [{ cartItemId: 501 }, { solutionItemId: 601 }, { selectionMode: 'solution', solutionItemId: 601 }]) {
      const test = await open({ props: { ...props, initialSnapshot: savedSnapshot, initialQuantity: 2 } })
      assert.equal(await group(test.page, '定制').getByRole('button', { name: '定制尺寸', exact: true }).getAttribute('aria-pressed'), 'true')
      assert.equal(await test.page.getByRole('textbox', { name: '板面尺寸长，单位毫米', exact: true }).inputValue(), '2400')
      assert.equal(await test.page.getByRole('textbox', { name: '板面尺寸高，单位毫米', exact: true }).inputValue(), '1200')
      await test.page.locator('.btn-add').click()
      if (props.selectionMode) {
        await test.page.waitForFunction(() => window.__submitted)
        const submitted = await test.page.evaluate(() => window.__submitted)
        assert.equal(submitted.itemId, 601); assert.equal(submitted.quantity, 2); assert.equal(submitted.unitPrice, 110)
        assertSnapshot(submitted.snapshot)
      } else {
        await test.page.getByText('选配已保存', { exact: true }).waitFor()
        assert.equal(test.writes[0].method, 'PUT')
        assert.equal(test.writes[0].path, props.cartItemId ? '/cart-items/501' : '/solution-items/601')
        assertSnapshot(test.writes[0].body.snapshot_json)
      }
      await close(test)
      results.push({ scenario: `restore-${props.cartItemId ? 'cart' : props.selectionMode ? 'solution-picker' : 'solution-item'}`, passed: true })
    }
    for (const scenario of ['customOnly', 'ordinary', 'multi']) {
      const test = await open({ scenario })
      if (scenario === 'customOnly') {
        assert.equal(await group(test.page, '板面尺寸').count(), 0)
        assert.equal(await group(test.page, '定制').count(), 1)
        assert.equal(await group(test.page, '定制').getByRole('textbox').count(), 3)
      } else if (scenario === 'ordinary') {
        assert.equal(await group(test.page, '定制').count(), 0)
        assert.equal(await group(test.page, '板面尺寸').getByRole('button').count(), 2)
      } else {
        assert.equal(await group(test.page, '定制').count(), 1)
        assert.equal(await group(test.page, '定制').getByRole('button', { name: '定制尺寸', exact: true }).count(), 2)
        await group(test.page, '定制').getByRole('group', { name: '板面尺寸', exact: true }).getByRole('button').click()
        await group(test.page, '定制').getByRole('group', { name: '机柜尺寸', exact: true }).getByRole('button').click()
        assert.equal(await group(test.page, '定制').getByRole('textbox').count(), 6)
        await fillDimensions(test.page)
        assert.equal(await test.page.getByRole('textbox', { name: '机柜尺寸长，单位毫米', exact: true }).inputValue(), '')
      }
      await close(test)
      results.push({ scenario, passed: true })
    }
  }
  await writeFile(join(output, 'results.json'), JSON.stringify(results, null, 2) + '\n')
  console.log(JSON.stringify({ passed: true, checks: results.length, output, results }, null, 2))
} finally {
  await browser?.close()
  await server?.close()
  await rm(cacheDir, { recursive: true, force: true })
}
