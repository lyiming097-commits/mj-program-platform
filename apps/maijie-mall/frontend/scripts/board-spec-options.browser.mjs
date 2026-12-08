import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__board-spec.js'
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
  onUpdateOption: value => { window.__selected = value },
})
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
window.__state = app._instance.setupState
`


function family(name, start, screens, sizes, styles = ['固定款'], structures = ['左右结构'], screenLabel = name === '大屏配套板' ? '大屏尺寸' : '屏幕尺寸') {
  const fields = [
    ...(screens.length ? [{ key: 'screen', label: screenLabel, options: [...screens, '定制尺寸'] }] : []),
    { key: 'style', label: '款式', options: styles },
    { key: 'structure', label: '结构', options: structures },
    { key: 'size', label: '书写板尺寸', options: sizes },
  ].map(field => ({ ...field, enabled: true, required: true,
    options: field.options.map(label => ({ key: label, label, enabled: true })),
  }))
  const values = Object.fromEntries(fields.map(field => [field.key, field.options[0].key]))
  const variants = [{ ...values }]
  if (name === '大屏配套板') variants.push({ ...values, screen: '98寸', size: '2.2m*1.4m' })
  if (name === '幕布配套板') variants.push({ ...values, screen: '120寸', size: '2m×1m' })
  if (name === '单书写板') variants.push({ ...values, style: '微动单板' }, { ...values, style: '壁挂式', structure: '双联' })
  const rows = variants.map((values, index) => ({
    id: start + index, product_archive_id: start + index, name: `${name}-${index + 1}`,
    brand: '迈杰', model: `BOARD-${start + index}`, status: 'active', guide_price: 100,
    category_path: ['自制设备', '教室板书系列产品'], commodity_values: values,
    commodity: { name: '组合书写板', shortName: `${name}(上架中，非终版)`, isRepresentative: index === 0 },
  }))
  return rows.map(row => ({ product: { ...row, commodity_products: rows }, archive: {
    id: row.id, name: row.name, shortName: row.name, commodity: row.commodity,
    commodityFields: fields.map(field => ({ ...field, valueOptionKey: row.commodity_values[field.key] })),
    parameterRows: [], optionalGroups: [], priceInfo: {},
  } }))
}
const products = [
  ...family('大屏配套板', 100, ['86寸', '98寸', '110寸'], ['2m*1.2m', '2.2m*1.4m']),
  ...family('幕布配套板', 200, ['120寸', '150寸', '180寸'], ['1.8m*1.2m', '2m*1.2m', '2m×1m']),
  // Deliberately shuffled: pair by physical size, never display position.
  ...family('LED配套板', 300, ['136寸（5㎡）', '298（25㎡）', '163寸（7㎡）', '244寸（16㎡）', '190寸（10㎡）'], ['90寸', '123寸', '101寸', '96寸', '112寸']),
  ...family('单书写板', 400, [], ['92寸', '100寸', '108寸', '113寸', '定制尺寸'], ['固定单板', '微动单板', '立柱式-联动升降', '立柱式-独立升降', '壁挂式'], ['单板', '单联', '双联', '三联']),
  ...family('其它商品', 500, ['86寸', '98寸', '110寸'], ['2m*1.2m', '2.2m*1.4m']),
  ...family('大屏配套板', 600, ['86寸', '98寸', '110寸'], ['2m*1.2m', '2.2m*1.4m'], ['固定款'], ['左右结构'], '屏幕尺寸'),
]
for (const [id, path] of [[700, process.env.MALL_BOARD_FIELDS_FIXTURE], [800, process.env.MALL_SINGLE_BOARD_FIELDS_FIXTURE]]) {
  if (!path) continue
  const archive = JSON.parse(readFileSync(path, 'utf8'))
  const row = {
    id, product_archive_id: id, name: `${id === 700 ? '大屏配套板' : '单书写板'}规格验收`, status: 'active', guide_price: 100,
    commodity: archive.commodity,
    commodity_values: Object.fromEntries(archive.commodityFields.map(field => [field.key, field.valueOptionKey])),
  }
  products.push({ product: { ...row, commodity_products: [row] }, archive: { ...archive, id, parameterRows: [], optionalGroups: [], priceInfo: {} } })
}
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-board-spec-'))
const output = process.env.MALL_TEST_OUTPUT
if (output) await mkdir(output, { recursive: true })
const server = await createServer({ root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null }, plugins: [{
  name: 'board-spec-fixture', resolveId: id => id === fixtureId ? id : null, load: id => id === fixtureId ? fixture : null,
  configureServer(vite) { vite.middlewares.use((req, res, next) => {
    if (req.url !== '/__board-spec') return next()
    res.setHeader('Content-Type', 'text/html')
    res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
  }) },
}] })
let browser
let cases = 0
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open(productId, mode = '', snapshot = null, width = 1440) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    page.setDefaultTimeout(15000)
    await page.addInitScript(({ productId, mode, snapshot }) => {
      window.__productId = productId; window.__mode = mode; window.__snapshot = snapshot
    }, { productId, mode, snapshot })
    const errors = [], writes = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('requestfailed', request => console.error('Request failed:', request.url(), request.failure()?.errorText))
    page.on('console', message => { if (message.type() === 'error') console.error(message.text()) })
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname
      if (!path.startsWith('/api/')) return route.continue()
      if (route.request().method() !== 'GET') writes.push(route.request().postDataJSON())
      const id = Number(path.match(/\/(\d+)(?:\/detail)?$/)?.[1])
      const item = products.find(item => item.product.id === id)
      const data = path.includes('/product-archive-products/') ? item?.archive : item?.product
      await route.fulfill({ json: { success: true, data: data || {}, message: '' } })
    })
    await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__board-spec`)
    await ready(page).catch(async error => {
      console.error({ errors, text: (await page.locator('body').innerText()).slice(0, 2500) })
      throw error
    })
    return { page, errors, writes }
  }
  const ready = page => page.waitForFunction(() => window.__state?.optionsReady && !window.__state.loading, null, { timeout: 60000 })
  const group = (page, label) => page.locator('.option-group').filter({ has: page.getByRole('heading', { name: label, exact: true }) })
  async function choose(page, label, value) {
    await group(page, label).getByRole('button', { name: value, exact: true }).click()
    await ready(page)
  }
  async function choices(page, label, expected, selected) {
    await ready(page)
    assert.deepEqual(await group(page, label).locator('.option-choice-label').allTextContents(), expected)
    if (selected) assert.equal(await group(page, label).getByRole('button', { name: selected, exact: true }).getAttribute('aria-pressed'), 'true')
    cases++
  }
  async function saved(test, key, expected, mode) {
    await test.page.locator('.btn-add').click()
    await test.page.waitForFunction(() => !window.__state.adding)
    const snapshot = mode ? await test.page.evaluate(() => window.__selected?.snapshot) : test.writes.at(-1)?.snapshot_json
    assert.ok(snapshot, 'selection must be submitted')
    assert.equal(snapshot.option_selection.find(group => group.key === key).products[0].label, expected)
    cases++
  }
  async function close(test) { assert.deepEqual(test.errors, []); await test.page.close() }

  if (!process.env.MALL_PREVIEW_ONLY) {
    for (const mode of ['', 'solution']) {
      const big = await open(100, mode)
      await choices(big.page, '大屏尺寸', ['86寸', '98寸'], '86寸')
      await choices(big.page, '书写板尺寸', ['2m*1.2m'], '2m*1.2m')
      await choose(big.page, '大屏尺寸', '98寸')
      await choices(big.page, '书写板尺寸', ['2.2m*1.4m'], '2.2m*1.4m')
      assert.equal(await big.page.evaluate(() => window.__state.product.id), 101)
      await saved(big, 'size', '2.2m*1.4m', mode)
      await choose(big.page, '大屏尺寸', '86寸')
      await choices(big.page, '书写板尺寸', ['2m*1.2m'], '2m*1.2m')
      await choose(big.page, '定制', '定制尺寸')
      await choices(big.page, '书写板尺寸', ['2m*1.2m', '2.2m*1.4m'], '2m*1.2m')
      await choose(big.page, '书写板尺寸', '2.2m*1.4m')
      await choose(big.page, '大屏尺寸', '86寸')
      await choices(big.page, '书写板尺寸', ['2m*1.2m'], '2m*1.2m')
      if (output && !mode) await big.page.screenshot({ path: join(output, 'big-screen.png'), fullPage: true })
      await close(big)

      const curtain = await open(200, mode)
      await choices(curtain.page, '书写板尺寸', ['1.8m*1.2m'], '1.8m*1.2m')
      await choose(curtain.page, '屏幕尺寸', '150寸')
      await choices(curtain.page, '书写板尺寸', ['2m*1.2m'], '2m*1.2m')
      for (const screen of ['180寸', '120寸', '150寸']) {
        await choose(curtain.page, '屏幕尺寸', screen)
        const expected = screen === '120寸' ? '1.8m*1.2m' : '2m*1.2m'
        await choices(curtain.page, '书写板尺寸', [expected], expected)
      }
      await saved(curtain, 'size', '2m*1.2m', mode)
      if (output && !mode) await curtain.page.screenshot({ path: join(output, 'curtain.png'), fullPage: true })
      await close(curtain)

      const led = await open(300, mode)
      for (const [screen, size] of [['136寸（5㎡）', '90寸'], ['163寸（7㎡）', '96寸'], ['190寸（10㎡）', '101寸'], ['244寸（16㎡）', '112寸'], ['298（25㎡）', '123寸']]) {
        await choose(led.page, '屏幕尺寸', screen)
        await choices(led.page, '书写板尺寸', [size], size)
      }
      await saved(led, 'size', '123寸', mode)
      await close(led)

      const single = await open(400, mode)
      for (const style of ['固定单板', '微动单板']) {
        await choose(single.page, '款式', style)
        await choices(single.page, '结构', ['单板'], '单板')
      }
      await choose(single.page, '款式', '壁挂式')
      await choices(single.page, '结构', ['单联', '双联', '三联'])
      await choices(single.page, '书写板尺寸', ['92寸'], '92寸')
      await choose(single.page, '结构', '双联')
      await choose(single.page, '款式', '微动单板')
      await choices(single.page, '结构', ['单板'], '单板')
      await saved(single, 'structure', '单板', mode)
      await close(single)
    }

    for (const [id, selected, label, options, expected] of [
      [100, { screen: '98寸', size: '2m*1.2m', 'commodity-style': 'commodity-product-100' }, '书写板尺寸', ['2.2m*1.4m'], '2.2m*1.4m'],
      [200, { screen: '120寸', size: '2m*1.2m' }, '书写板尺寸', ['1.8m*1.2m'], '1.8m*1.2m'],
      [201, { screen: '120寸', size: '2m×1m', 'commodity-style': 'commodity-product-201' }, '书写板尺寸', ['1.8m*1.2m'], '1.8m*1.2m'],
      [201, { screen: '150寸', size: '2m×1m' }, '书写板尺寸', ['2m*1.2m'], '2m*1.2m'],
      [200, { screen: '180寸', size: '2m×1m' }, '书写板尺寸', ['2m*1.2m'], '2m*1.2m'],
      [400, { style: '微动单板', structure: '三联' }, '结构', ['单板'], '单板'],
    ]) {
      const restored = await open(id, 'solution', { option_selection: Object.entries(selected).map(([key, selected]) => ({ key, selected })) })
      await choices(restored.page, label, options, expected)
      await saved(restored, label === '结构' ? 'structure' : 'size', expected, 'solution')
      await close(restored)
    }
    for (const mode of ['', 'solution']) {
      for (const id of [400, ...(process.env.MALL_SINGLE_BOARD_FIELDS_FIXTURE ? [800] : [])]) {
        const fields = products.find(item => item.product.id === id).archive.commodityFields
        const field = label => fields.find(item => item.label === label)
        const key = (label, value) => field(label).options.find(option => option.label === value).key
        for (const style of ['立柱式-联动升降', '立柱式-独立升降', '壁挂式']) {
          const test = await open(id, mode, { option_selection: [
            { key: field('款式').key, selected: key('款式', style) },
            { key: field('结构').key, selected: key('结构', '单板') },
            { key: field('书写板尺寸').key, selected: key('书写板尺寸', '108寸') },
          ] })
          await choices(test.page, '结构', ['单联', '双联', '三联'], '单联')
          await choices(test.page, '书写板尺寸', ['92寸'], '92寸')
          await saved(test, field('结构').key, '单联', mode)
          await saved(test, field('书写板尺寸').key, '92寸', mode)
          await choose(test.page, '结构', '双联')
          await choose(test.page, '款式', '固定单板')
          await choices(test.page, '结构', ['单板'], '单板')
          await choose(test.page, '书写板尺寸', '113寸')
          await choose(test.page, '款式', style)
          await choices(test.page, '结构', ['单联', '双联', '三联'], '单联')
          await choices(test.page, '书写板尺寸', ['92寸'], '92寸')
          assert.equal(await group(test.page, '定制').getByRole('button', { name: '定制尺寸', exact: true }).count(), 0)
          await close(test)
        }
      }
    }
    const singlePhone = await open(400, '', null, 390)
    await choose(singlePhone.page, '款式', '壁挂式')
    await choices(singlePhone.page, '结构', ['单板', '单联', '双联', '三联'])
    await choices(singlePhone.page, '书写板尺寸', ['92寸', '100寸', '108寸', '113寸'])
    await choose(singlePhone.page, '书写板尺寸', '108寸')
    await singlePhone.page.setViewportSize({ width: 1024, height: 768 })
    await choices(singlePhone.page, '结构', ['单联', '双联', '三联'])
    await choices(singlePhone.page, '书写板尺寸', ['92寸'], '92寸')
    await close(singlePhone)
    for (const mode of ['', 'solution']) {
      for (const id of [600, ...(process.env.MALL_BOARD_FIELDS_FIXTURE ? [700] : [])]) {
        const test = await open(id, mode)
        const label = id === 600 ? '屏幕尺寸' : '大屏尺寸'
        await choices(test.page, label, ['86寸', '98寸'], '86寸')
        for (const [screen, size] of [['86寸', '2m*1.2m'], ['98寸', '2.2m*1.4m'], ['86寸', '2m*1.2m']]) {
          await choose(test.page, label, screen)
          await choices(test.page, '书写板尺寸', [size], size)
        }
        const fields = products.find(item => item.product.id === id).archive.commodityFields
        await saved(test, fields.find(field => field.label === '书写板尺寸').key, '2m*1.2m', mode)
        await close(test)
      }
    }
    for (const mode of ['', 'solution']) {
      const restored = await open(100, mode, { option_selection: [{ key: 'screen', selected: '110寸' }] })
      await choices(restored.page, '大屏尺寸', ['86寸', '98寸'], '86寸')
      await choices(restored.page, '书写板尺寸', ['2m*1.2m'], '2m*1.2m')
      await saved(restored, 'screen', '86寸', mode)
      await close(restored)
    }
    const resized = await open(100, '', null, 390)
    await choices(resized.page, '大屏尺寸', ['86寸', '98寸', '110寸'], '86寸')
    await choose(resized.page, '大屏尺寸', '110寸')
    await resized.page.setViewportSize({ width: 1024, height: 768 })
    await choices(resized.page, '大屏尺寸', ['86寸', '98寸'], '86寸')
    await choices(resized.page, '书写板尺寸', ['2m*1.2m'], '2m*1.2m')
    await saved(resized, 'screen', '86寸', '')
    await close(resized)
    const unrelated = await open(500)
    await choices(unrelated.page, '屏幕尺寸', ['86寸', '98寸', '110寸'], '86寸')
    await choices(unrelated.page, '书写板尺寸', ['2m*1.2m', '2.2m*1.4m'], '2m*1.2m')
    await close(unrelated)
    for (const [id, label, all] of [[100, '书写板尺寸', ['2m*1.2m', '2.2m*1.4m']], [200, '书写板尺寸', ['1.8m*1.2m', '2m*1.2m', '2m×1m']], [300, '书写板尺寸', ['90寸', '123寸', '101寸', '96寸', '112寸']], [400, '结构', ['单板', '单联', '双联', '三联']]]) {
      const phone = await open(id, '', null, 390)
      await choices(phone.page, label, all, all[0])
      if (id === 100) {
        await choose(phone.page, label, '2.2m*1.4m')
        await phone.page.setViewportSize({ width: 1024, height: 768 })
        await choices(phone.page, label, ['2m*1.2m'], '2m*1.2m')
      }
      await close(phone)
    }
  }
  if (process.env.MALL_PREVIEW_ORIGIN) {
    const origin = process.env.MALL_PREVIEW_ORIGIN
    for (const [id, source, value, target, expected] of [
      [100, '大屏尺寸', '86寸', '书写板尺寸', ['2m*1.2m']],
      [100, '大屏尺寸', '98寸', '书写板尺寸', ['2.2m*1.4m']],
      [600, '屏幕尺寸', '98寸', '书写板尺寸', ['2.2m*1.4m']],
      ...(process.env.MALL_BOARD_FIELDS_FIXTURE ? [
        [700, '大屏尺寸', '86寸', '书写板尺寸', ['2m*1.2m']],
        [700, '大屏尺寸', '98寸', '书写板尺寸', ['2.2m*1.4m']],
      ] : []),
      [201, '屏幕尺寸', '120寸', '书写板尺寸', ['1.8m*1.2m']],
      [200, '屏幕尺寸', '150寸', '书写板尺寸', ['2m*1.2m']],
      [200, '屏幕尺寸', '180寸', '书写板尺寸', ['2m*1.2m']],
      [300, '屏幕尺寸', '298（25㎡）', '书写板尺寸', ['123寸']],
      [400, '款式', '微动单板', '结构', ['单板']],
      ...[400, ...(process.env.MALL_SINGLE_BOARD_FIELDS_FIXTURE ? [800] : [])].flatMap(id => ['立柱式-联动升降', '立柱式-独立升降', '壁挂式'].map(style => [id, '款式', style, '结构', ['单联', '双联', '三联']])),
    ]) {
      const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
      await page.addInitScript(origin => {
        const NativeWebSocket = window.WebSocket
        window.WebSocket = class extends NativeWebSocket {
          constructor(url, protocols) {
            const socket = new URL(url, location.href)
            if (socket.pathname.includes('/__preview/ws/maijie-mall')) {
              const target = new URL(origin)
              socket.host = target.host
              socket.protocol = target.protocol === 'https:' ? 'wss:' : 'ws:'
            }
            super(socket.href, ...(protocols === undefined ? [] : [protocols]))
          }
        }
      }, origin)
      const errors = []
      page.on('pageerror', error => errors.push(error.message))
      // Exercise the running preview's real router and drawer with isolated
      // API responses. No login permissions or production data are changed.
      await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
      await page.route('**/api/**', async route => {
        const path = new URL(route.request().url()).pathname
        if (!path.startsWith('/api/')) return route.continue()
        if (path === '/api/auth/session/validate') return route.fulfill({ json: { userId: 'isolated', name: '隔离验收', canUseSystemAdmin: true } })
        const productId = Number(path.match(/\/(\d+)(?:\/detail)?$/)?.[1])
        const item = products.find(item => item.product.id === productId)
        let data = { items: [], total: 0 }
        if (path.endsWith('/auth/me')) data = { id: 1, name: '隔离验收', permissions: ['*'], roles: ['admin'] }
        else if (path.includes('/product-archive-products/')) data = item?.archive || {}
        else if (path.includes('/products/')) data = item?.product || {}
        await route.fulfill({ json: { success: true, data, message: '' } })
      })
      await page.goto(`${origin}/maijie-mall/#/product/${id}`)
      await group(page, source).getByRole('button', { name: value, exact: true }).click({ timeout: 60000 })
      await page.waitForFunction(({ target, expected }) => {
        const section = [...document.querySelectorAll('.option-group')].find(node => node.querySelector('h2')?.textContent.trim() === target)
        return section && JSON.stringify([...section.querySelectorAll('.option-choice-label')].map(node => node.textContent.trim())) === JSON.stringify(expected)
      }, { target, expected })
      if ([400, 800].includes(id) && value !== '微动单板') {
        assert.deepEqual(await group(page, '书写板尺寸').locator('.option-choice-label').allTextContents(), ['92寸'])
        assert.equal(await group(page, '定制').getByRole('button', { name: '定制尺寸', exact: true }).count(), 0)
      }
      if ([100, 600, 700].includes(id)) assert.deepEqual(await group(page, source).locator('.option-choice-label').allTextContents(), ['86寸', '98寸'])
      if (output) await page.screenshot({ path: join(output, `preview-${id}-${value}.png`), fullPage: true })
      assert.deepEqual(errors, [])
      await page.close()
      cases++
    }
  }
  console.log(JSON.stringify({ passed: true, cases, output, preview: process.env.MALL_PREVIEW_ORIGIN || null, coverage: '四类规则、双入口提交、标准产品切换、定制、幕布标准屏幕严格单尺寸、旧2m×1m快照纠正、其它商品、手机不变与窗口切换；预览模式验证真实路由/抽屉' }))
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
