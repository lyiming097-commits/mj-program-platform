import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-lectern-length-'))
const output = process.env.MALL_TEST_OUTPUT || join(tmpdir(), 'mall-lectern-length')
await mkdir(output, { recursive: true })
const reason = '不支持此长度，易造成整体比例失衡，影响外观效果'
const unavailable = '暂时无法确认讲台支持的长度，请重试'
const fixtureId = '/__lectern-length.js'
const fixture = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import ProductDetail from '/src/pages/ProductDetail.vue'
const params = new URLSearchParams(location.search)
const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: ProductDetail }] })
await router.push(params.get('mode') === 'direct-solution' ? '/?solution_id=42' : '/'); await router.isReady()
const props = { productId: 101, embedded: true }
if (params.has('initial')) props.initialSnapshot = { option_selection: [{ key: 'length', label: '长度', selected: params.get('initial') }] }
if (params.get('mode') === 'picker') props.selectionMode = 'solution'
if (params.get('mode') === 'cart-edit') props.cartItemId = 15
if (params.get('mode') === 'solution-edit') { props.selectionMode = 'solution'; props.solutionItemId = 15 }
window.__events = []
props.onSelectOption = value => window.__events.push(value)
props.onUpdateOption = value => window.__events.push(value)
const app = createApp(ProductDetail, props)
for (const [name, icon] of Object.entries(icons)) app.component(name, icon)
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
window.__state = app._instance.setupState
`
const server = await createServer({
  root, cacheDir, base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{ name: 'lectern-length-fixture', resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req, res, next) => {
      if (!req.url.startsWith('/__lectern-length?')) return next()
      res.setHeader('Content-Type', 'text/html')
      // Match the real drawer host used by the embedded product detail, including its navigation teleport target.
      res.end('<div class="el-drawer" style="position:relative;width:100%;height:auto"><div id="app"></div></div><script type="module" src="' + fixtureId + '"></script>')
    }) },
  }],
})
let browser
const results = []
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  async function open({ width = 1440, kind = 'partial', initial = '', mode = '', accessoryMode = '' } = {}) {
    const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 960 }, hasTouch: width === 390 })
    const errors = [], writes = [], diagnostics = []
    page.on('console', message => { if (message.type() === 'error') diagnostics.push(message.text()) })
    page.on('response', response => { if (response.status() >= 400) diagnostics.push(`${response.status()} ${response.url()}`) })
    let failMall = kind === 'mall-outage'
    let failArchive = kind === 'outage'
    let failAccessories = accessoryMode === 'timeout'
    let releaseAccessories, onDelayedStarted, onDelayedFulfilled
    const delayedStarted = new Promise(resolve => { onDelayedStarted = resolve })
    const delayedRequested = new Promise(resolve => { onDelayedFulfilled = resolve })
    const batchRequests = [], legacyRequests = []
    const category = kind === 'other' ? '板书系列产品' : '讲台系列产品'
    const members = (kind === 'single' ? [101] : kind === 'all' ? [101, 102, 103] : [101, 102]).map((id, index) => {
      const length = kind === 'none' || (kind === 'unavailable-representative' && id === 101) ? '1800' : kind === 'missing-map' || (kind === 'partial-map' && id === 102) ? '' : kind === 'reported' ? String(index === 0 ? 1600 : 1400) : String(1200 + index * 200)
      return { id, product_archive_id: id + 800, name: `讲台${length}`, category_name: kind === 'fourth' ? '乐享款' : category,
        category_path: ['自制设备', '智能讲台系列产品', category, ...(kind === 'fourth' ? ['乐享款'] : [])],
        status: 'active', guide_price: 100, display_price: 100,
        commodity_values: { length }, commodity: { id: 81, name: '讲台测试商品', representativeProductId: 901, isRepresentative: id === 101, commodityValues: { length } },
      }
    })
    const accessory = archiveId => ({ id: archiveId + 10, product_archive_id: archiveId, name: `配件 ${archiveId}`, guide_price: 60, display_price: 70 })
    await page.route('**/api/**', async route => {
      const req = route.request(), url = new URL(req.url()), path = url.pathname
      if (!path.startsWith('/api/')) return route.continue()
      if (req.method() !== 'GET') {
        writes.push({ path, method: req.method(), body: req.postDataJSON() })
        return route.fulfill({ json: { success: true, data: { id: 15 } } })
      }
      if (accessoryMode && path.endsWith('/products/options')) {
        const ids = url.searchParams.get('product_archive_ids').split(',').map(Number)
        batchRequests.push(ids)
        if (accessoryMode === 'legacy') return route.fulfill({ status: 404, json: {} })
        if (accessoryMode === 'forbidden') return route.fulfill({ status: 403, json: {} })
        if (accessoryMode === 'delayed' && ids.includes(2001) && batchRequests.filter(batch => batch.includes(2001)).length === 1) {
          await new Promise(resolve => { releaseAccessories = resolve; onDelayedStarted() })
          try {
            return await route.fulfill({ json: { success: true, data: ids.map(id => ({ ...accessory(id), name: '过期配件', display_price: 999 })) } })
          } finally {
            onDelayedFulfilled()
          }
        }
        if (failAccessories) return route.fulfill({ status: 502, json: {} })
        if (['confirmed-zero', 'missing-price', 'optional-missing-price'].includes(accessoryMode)) {
          return route.fulfill({ json: { success: true, data: [{ ...accessory(2001), guide_price: 0, display_price: null }] } })
        }
        if (accessoryMode === 'missing-default-with-alternative') {
          return route.fulfill({ json: { success: true, data: ids.map(id => id === 2001
            ? { ...accessory(id), guide_price: 0, display_price: null }
            : accessory(id)) } })
        }
        return route.fulfill({ json: { success: true, data: ids.map(accessory) } })
      }
      if (accessoryMode && path.endsWith('/products') && url.searchParams.has('product_archive_id')) {
        const archiveId = Number(url.searchParams.get('product_archive_id'))
        legacyRequests.push(archiveId)
        if (failAccessories) return route.fulfill({ status: 502, json: {} })
        return route.fulfill({ json: { success: true, data: { items: [accessory(archiveId)] } } })
      }
      const id = Number(path.match(/\/products\/(101|102|103)$/)?.[1])
      const archiveId = Number(path.match(/product-archive-products\/(901|902|903)\/detail$/)?.[1])
      if (id && failMall) return route.fulfill({ status: 502, json: {} })
      const optionArchiveId = Number(path.match(/product-archive-products\/(2001|2002)\/detail$/)?.[1])
      if (optionArchiveId) {
        if (['confirmed-zero', 'missing-price', 'optional-missing-price'].includes(accessoryMode)) {
          return route.fulfill({ status: 404, json: {} })
        }
        return route.fulfill({ json: { success: true, data: { id: optionArchiveId, parameterRows: [] } } })
      }
      if (archiveId && failArchive) return route.fulfill({ status: 503, json: { message: '测试档案暂不可用' } })
      const member = members.find(row => row.id === id || row.product_archive_id === archiveId) || members[0]
      const archive = { id: archiveId, name: member.name, category, productDomain: '自制设备', levelTwo: '智能讲台系列产品',
        commodity: member.commodity,
        commodityFields: [{ key: 'length', label: '长度', required: true, enabled: true, valueOptionKey: member.commodity_values.length,
          options: ['1200', '1400', '1600'].map(key => ({ key, label: key + 'mm', enabled: true })) }],
        optionalGroups: accessoryMode ? [
          { id: 1, name: '支架', required: accessoryMode !== 'optional-missing-price', items: [
            { productId: archiveId === 902 ? 2002 : 2001, name: '档案配件', ...(accessoryMode === 'confirmed-zero' ? { priceInfo: { a1Auto: '0.00' } } : {}) },
            ...(accessoryMode === 'missing-default-with-alternative' ? [{ productId: 2002 }] : []),
          ] },
          { id: 2, name: '显示屏', items: [{ productId: archiveId === 902 ? 2002 : 2001, name: '档案配件', ...(accessoryMode === 'confirmed-zero' ? { priceInfo: { a1Auto: 0 } } : {}) }] },
        ] : [], parameterRows: [],
      }
      const data = id ? { ...member, commodity_products: members } : archiveId ? archive
        : path.endsWith('/solutions/42') ? { id: 42, opportunity_order_type: '产品销售' } : { items: [], total: 0 }
      return route.fulfill({ json: { success: true, data } })
    })
    page.on('pageerror', error => errors.push(error.message))
    const params = new URLSearchParams({ mode, ...(initial ? { initial } : {}) })
    await page.goto(`${origin}/__lectern-length?${params}`)
    if (kind === 'mall-outage') await page.getByRole('alert').filter({ hasText: '商品详情暂时无法读取' }).waitFor()
    else if (accessoryMode !== 'delayed') await page.waitForFunction(() => window.__state?.optionsReady).catch(async error => {
      console.error(JSON.stringify({ kind, mode, errors, diagnostics, html: await page.content() }))
      throw error
    })
    return {
      page, writes, errors, diagnostics, batchRequests, legacyRequests,
      recover: () => { failArchive = false },
      recoverMall: () => { failMall = false },
      recoverAccessories: () => { failAccessories = false },
      releaseAccessories: () => releaseAccessories?.(),
      delayedStarted, delayedRequested,
    }
  }
  const lengthButton = (page, length) => page.getByRole('button', { name: new RegExp('^' + length + 'mm') })
  const submit = page => page.locator('.btn-add')
  async function done(test, name) {
    assert.deepEqual(test.errors, [], name)
    if (!name.endsWith('outage')) assert.deepEqual(test.diagnostics, [], name + ' console/network errors')
    const bounds = await test.page.locator('.detail-info').evaluate(el => ({
      right: el.getBoundingClientRect().right, width: innerWidth,
      scroll: el.scrollWidth, client: el.clientWidth,
    }))
    assert.ok(bounds.right <= bounds.width + 1 && bounds.scroll <= bounds.client + 1, name + ' option panel overflow: ' + JSON.stringify(bounds))
    results.push(name)
    console.log(`通过：${name}`)
    await test.page.close()
  }
  for (const width of [1440, 1024, 390]) {
    const test = await open({ width })
    assert.equal(await lengthButton(test.page, 1600).isDisabled(), true)
    assert.equal((await lengthButton(test.page, 1600).innerText()).trim(), '1600mm')
    assert.equal(await lengthButton(test.page, 1200).getAttribute('aria-pressed'), 'true')
    assert.equal(await test.page.locator('.lectern-length-status, .option-panel .el-alert').count(), 0)
    const info = test.page.getByRole('button', { name: '查看1600mm不支持原因', exact: true })
    const tooltip = test.page.getByRole('tooltip').filter({ hasText: reason })
    if (width === 390) await info.tap()
    else await info.hover()
    await tooltip.waitFor({ state: 'visible' })
    const box = await tooltip.boundingBox()
    assert.ok(box.x >= 0 && box.x + box.width <= width + 1, 'reason stays inside viewport')
    assert.equal(await lengthButton(test.page, 1200).getAttribute('aria-pressed'), 'true')
    await test.page.keyboard.press('Escape')
    await tooltip.waitFor({ state: 'hidden' })
    if (width !== 390) {
      await test.page.mouse.move(0, 0)
      await info.focus()
      await tooltip.waitFor({ state: 'visible' })
      await test.page.keyboard.press('Escape')
      await tooltip.waitFor({ state: 'hidden' })
      assert.equal(await info.evaluate(el => el === document.activeElement), true)
    }
    await lengthButton(test.page, 1400).click()
    await test.page.waitForFunction(() => window.__state.product.id === 102 && window.__state.optionsReady)
    assert.equal(await submit(test.page).isEnabled(), true)
    await submit(test.page).click()
    await test.page.waitForTimeout(100)
    assert.equal(test.writes.length, 1)
    assert.equal(test.writes[0].body.product_id, 102)
    assert.equal(test.writes[0].body.snapshot_json.custom_option_product, undefined)
    assert.equal(await test.page.locator('.lectern-length-status').count(), 0)
    await test.page.locator('.option-panel').screenshot({ path: join(output, `length-${width}.png`), animations: 'disabled' })
    await done(test, `partial-${width}`)
  }
  for (const width of [1440, 390]) {
    const test = await open({ width, kind: 'reported' })
    assert.equal(await lengthButton(test.page, 1600).getAttribute('aria-pressed'), 'true')
    assert.equal(await lengthButton(test.page, 1200).isDisabled(), true)
    assert.equal(await test.page.locator('.lectern-length-status, .option-panel .el-alert').count(), 0)
    const disabledLabel = lengthButton(test.page, 1200).locator('.option-choice-label')
    assert.equal(await disabledLabel.evaluate(el => getComputedStyle(el).color), 'rgb(100, 116, 139)')
    await test.page.locator('.option-panel').screenshot({ path: join(output, `reported-${width}.png`), animations: 'disabled' })
    await done(test, `reported-1600-selected-${width}`)
  }
  for (const kind of ['all', 'single', 'fourth', 'unavailable-representative']) {
    const test = await open({ kind })
    assert.equal(await lengthButton(test.page, 1600).isDisabled(), kind !== 'all')
    assert.equal(await submit(test.page).isEnabled(), true)
    if (kind === 'unavailable-representative') assert.equal(await lengthButton(test.page, 1400).getAttribute('aria-pressed'), 'true')
    if (kind === 'all') assert.equal(await test.page.getByText(reason, { exact: true }).count(), 0)
    await done(test, kind)
  }
  for (const [mode, width] of [['', 1440], ['picker', 1440], ['cart-edit', 1440], ['solution-edit', 1440], ['direct-solution', 1440], ['cart-edit', 390]]) {
    const test = await open({ initial: '1600', mode, width })
    assert.equal(await lengthButton(test.page, 1600).getAttribute('aria-pressed'), 'true')
    assert.equal(await submit(test.page).isDisabled(), true)
    const notice = test.page.locator('.lectern-length-status')
    assert.equal(await notice.innerText(), '原选长度 1600mm 暂不支持，请重新选择。')
    const metrics = await notice.evaluate(el => ({ height: el.getBoundingClientRect().height, font: parseFloat(getComputedStyle(el).fontSize) }))
    assert.ok(metrics.height <= 60 && metrics.font <= 13, 'historical notice stays compact')
    if (!mode) await test.page.locator('.option-panel').screenshot({ path: join(output, 'historical-length.png'), animations: 'disabled' })
    assert.equal(await test.page.getByText('需要定制', { exact: true }).count(), 0)
    await test.page.evaluate(() => window.__state.addToCart())
    assert.equal(test.writes.length, 0)
    assert.deepEqual(await test.page.evaluate(() => window.__events), [])
    await lengthButton(test.page, 1200).click()
    assert.equal(await test.page.locator('.lectern-length-status').count(), 0)
    assert.equal(await submit(test.page).isEnabled(), true)
    await submit(test.page).click()
    await test.page.waitForTimeout(100)
    if (['picker', 'solution-edit'].includes(mode)) assert.equal((await test.page.evaluate(() => window.__events)).length, 1)
    else assert.equal(test.writes.length, 1)
    await done(test, `history-${mode || 'cart'}-${width}`)
  }
  for (const kind of ['none', 'missing-map', 'outage']) {
    const test = await open({ kind })
    assert.equal(await submit(test.page).isDisabled(), true)
    await test.page.evaluate(() => window.__state.addToCart())
    assert.equal(test.writes.length, 0)
    if (kind !== 'none') {
      await test.page.getByText(unavailable, { exact: true }).first().waitFor()
      assert.equal(await test.page.getByText(reason, { exact: true }).count(), 0)
    }
    if (kind === 'outage') {
      test.recover()
      await test.page.getByRole('button', { name: '重新读取长度', exact: true }).click()
      await test.page.waitForFunction(() => window.__state.optionsReady && !window.__state.lecternLengthBlocked)
      assert.equal(await submit(test.page).isEnabled(), true)
    }
    await done(test, kind)
  }
  const partialMap = await open({ kind: 'partial-map' })
  assert.equal(await submit(partialMap.page).isEnabled(), true)
  assert.equal(await lengthButton(partialMap.page, 1600).isDisabled(), true)
  await partialMap.page.getByText(unavailable, { exact: true }).waitFor()
  assert.equal(await partialMap.page.getByText(reason, { exact: true }).count(), 0)
  await done(partialMap, 'partial-mapping-keeps-known-length')
  const removed = await open({ initial: '1800' })
  assert.equal(await submit(removed.page).isDisabled(), true)
  await lengthButton(removed.page, 1200).click()
  assert.equal(await submit(removed.page).isEnabled(), true)
  await done(removed, 'removed-historical-option')
  const other = await open({ kind: 'other', initial: '1600' })
  assert.equal(await lengthButton(other.page, 1600).isEnabled(), true)
  await other.page.getByText('需要定制', { exact: true }).waitFor()
  assert.equal(await submit(other.page).isEnabled(), true)
  await submit(other.page).click()
  await other.page.waitForTimeout(100)
  assert.equal(other.writes[0].body.snapshot_json.custom_option_product, true)
  await done(other, 'other-series-customization')

  const progressive = await open({ accessoryMode: 'delayed' })
  await progressive.page.getByText('正在读取配件和价格…').waitFor()
  await progressive.delayedStarted
  assert.deepEqual(progressive.batchRequests, [[2001]])
  assert.equal(await lengthButton(progressive.page, 1400).isEnabled(), true)
  assert.equal(await submit(progressive.page).isDisabled(), true)
  assert.equal(await progressive.page.getByRole('heading', { name: '支架', exact: true }).count(), 0)
  await lengthButton(progressive.page, 1400).click()
  await progressive.page.getByRole('heading', { name: '支架', exact: true }).waitFor()
  await progressive.page.getByRole('button', { name: /配件 2002/ }).first().waitFor()
  assert.deepEqual(progressive.batchRequests, [[2001], [2002]])
  assert.equal(await progressive.page.getByRole('button', { name: /配件 2001/ }).count(), 0)
  assert.equal(await lengthButton(progressive.page, 1400).getAttribute('aria-pressed'), 'true')
  assert.equal(await submit(progressive.page).isEnabled(), true)
  await lengthButton(progressive.page, 1200).click()
  await progressive.page.getByRole('button', { name: /配件 2001/ }).first().waitFor()
  progressive.releaseAccessories()
  await progressive.delayedRequested
  assert.deepEqual(progressive.batchRequests, [[2001], [2002], [2001]])
  assert.equal(await progressive.page.getByText('过期配件').count(), 0)
  assert.equal(await lengthButton(progressive.page, 1200).getAttribute('aria-pressed'), 'true')
  assert.deepEqual(progressive.writes, [])
  await done(progressive, 'desktop-length-before-options-and-variant-race')

  const mobileProgressive = await open({ width: 390, accessoryMode: 'delayed' })
  await mobileProgressive.page.getByText('正在准备可选配置...').waitFor()
  assert.equal(await lengthButton(mobileProgressive.page, 1400).count(), 0)
  await mobileProgressive.delayedStarted
  mobileProgressive.releaseAccessories()
  await lengthButton(mobileProgressive.page, 1400).waitFor()
  assert.deepEqual(mobileProgressive.batchRequests, [[2001]])
  await done(mobileProgressive, 'mobile-keeps-options-together')

  for (const accessoryMode of ['legacy', 'timeout', 'forbidden', 'confirmed-zero', 'missing-price', 'optional-missing-price']) {
    const test = await open({ accessoryMode })
    assert.deepEqual(test.batchRequests, [[2001]])
    assert.deepEqual(test.legacyRequests, accessoryMode === 'legacy' ? [2001] : [])
    if (accessoryMode === 'timeout') {
      const alert = test.page.getByRole('alert').filter({ hasText: '配件或价格暂时无法读取' })
      await alert.waitFor()
      assert.equal(await submit(test.page).isDisabled(), true)
      assert.equal(await lengthButton(test.page, 1400).isEnabled(), true)
      assert.equal(await test.page.getByText('暂无可选配置').count(), 0)
      test.recoverAccessories()
      await alert.getByRole('button', { name: '重试' }).click()
      await test.page.getByRole('heading', { name: '支架', exact: true }).waitFor()
      assert.equal(await submit(test.page).isEnabled(), true)
      assert.deepEqual(test.batchRequests, [[2001], [2001]])
    } else {
      const canSubmit = ['legacy', 'confirmed-zero', 'optional-missing-price'].includes(accessoryMode)
      assert.equal(await submit(test.page).isEnabled(), canSubmit)
      if (accessoryMode === 'forbidden') await test.page.getByRole('alert').filter({ hasText: '配件或价格暂时无法读取' }).waitFor()
      if (accessoryMode === 'missing-price') await test.page.getByText('所选配件或必选配件组暂无可用价格').waitFor()
      if (['missing-price', 'optional-missing-price'].includes(accessoryMode)) {
        assert.equal(await test.page.getByRole('button', { name: /配件 2001.*待核价/ }).first().isDisabled(), true)
      }
    }
    assert.deepEqual(test.errors, [])
    results.push(`option-batch-${accessoryMode}`)
    await test.page.close()
  }
  const missingDefault = await open({ accessoryMode: 'missing-default-with-alternative' })
  assert.deepEqual(missingDefault.batchRequests, [[2001, 2002]])
  assert.equal(await missingDefault.page.getByRole('button', { name: /配件 2001.*待核价/ }).first().getAttribute('aria-pressed'), 'true')
  assert.equal(await submit(missingDefault.page).isDisabled(), true)
  await missingDefault.page.getByRole('button', { name: /配件 2002/ }).click()
  assert.equal(await submit(missingDefault.page).isEnabled(), true)
  await submit(missingDefault.page).click()
  await missingDefault.page.waitForFunction(() => !window.__state.adding)
  const bracket = missingDefault.writes[0].body.snapshot_json.option_selection.find(group => group.label === '支架')
  assert.equal(bracket.products[0].product_id, 2002)
  await done(missingDefault, 'option-batch-missing-default-with-alternative')

  const mallOutage = await open({ kind: 'mall-outage' })
  const mallAlert = mallOutage.page.getByRole('alert').filter({ hasText: '商品详情暂时无法读取' })
  assert.equal(await submit(mallOutage.page).count(), 0)
  mallOutage.recoverMall()
  await mallAlert.getByRole('button', { name: '重试' }).click()
  await lengthButton(mallOutage.page, 1400).waitFor()
  assert.equal(await submit(mallOutage.page).isEnabled(), true)
  await done(mallOutage, 'mall-outage')
  await writeFile(join(output, 'results.json'), JSON.stringify({ passed: results }, null, 2))
  console.log(`讲台长度浏览器回归通过：${results.length} 场景，证据 ${output}`)
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
