import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const output = process.env.MALL_TEST_OUTPUT || await mkdtemp(join(tmpdir(), 'mall-attribute-'))
await mkdir(output, { recursive: true })
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-attribute-vite-'))
const server = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)), cacheDir,
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
})
let browser
const results = []
try {
  await server?.listen()
  const origin = process.env.MALL_FRONTEND_ORIGIN || `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function setup({ width = 1440, editable = true, scopeDenied = false, permissionFailure = false, partner = false, legacyBackend = false } = {}) {
    const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 960 } })
    page.setDefaultTimeout(15000)
    const errors = [], writes = [], archiveReads = []
    page.on('pageerror', error => {
      // The managed preview advertises its public WSS port; loopback checks
      // cannot open that socket. Business/UI exceptions still fail the test.
      if (process.env.MALL_FRONTEND_ORIGIN && error.message === 'WebSocket closed without opened.') return
      errors.push(error.message)
    })
    page.on('console', message => { if (message.type() === 'error' && !message.text().includes('WebSocket') && !message.text().includes('[vite]')) console.error(message.text()) })
    page.on('requestfailed', request => console.error('Request failed:', request.url(), request.failure()?.errorText))
    const state = { fail: 0, delay: 0, readFail: false, items: {
      68: { id: 68, name: '测试商品A', shortName: '测试商品A', status: '启用', commodityAttribute: '明星商品', revision: 'r1' },
      69: { id: 69, name: '测试商品B', shortName: '测试商品B', status: '启用', commodityAttribute: '普通商品', revision: 'r1' },
    } }
    if (partner) {
      for (const item of Object.values(state.items)) {
        item.productDomain = '合作设备'
        item.commodityAttribute = legacyBackend ? '普通商品' : '待评估'
        if (!legacyBackend) item.commodityAttributeOptions = ['主推', '次推', '备选', '待评估']
      }
    }
    const domain = partner ? '合作设备' : '自制设备'
    const cards = Object.values(state.items).map((commodity, index) => ({
      id: 1204 + index, name: commodity.name, full_name: commodity.name, status: 'active', lifecycle: '成熟产品', unit: '台',
      product_archive_id: 304 + index, category_id: 3, category_name: '讲台', category_path: [domain, '讲台系列', '讲台'],
      is_commodity: true, commodity: { ...commodity }, commodity_products: [], guide_price: 7500, display_price: 7500,
      display_price_label: '媒体价格', media: [],
    }))
    cards.push({ ...cards[0], id: 1206, name: '独立产品', commodity: null, is_commodity: false })
    await page.addInitScript(() => sessionStorage.setItem('mj_program_login_session', JSON.stringify({ userId: 'isolated-attribute', name: '隔离测试', sessionId: 'isolated' })))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const req = route.request(), path = new URL(req.url()).pathname
      if (!path.startsWith('/api/')) return route.continue()
      if (path === '/api/auth/session/validate') return route.fulfill({ json: { userId: 'isolated-attribute', name: '隔离测试', sessionId: 'isolated', canUseSystemAdmin: false } })
      if (path === '/api/product-archive/product-field-permissions/') {
        return route.fulfill({ status: permissionFailure ? 503 : 200, json: { ok: !permissionFailure, canManage: false, effective: { commodityInfo: editable ? 'edit' : 'readonly' } } })
      }
      if (path.startsWith('/api/product-archive/commodities/')) {
        const id = Number(path.split('/').at(-2))
        if (req.method() === 'GET') {
          archiveReads.push(id)
          if (scopeDenied || state.readFail) return route.fulfill({ status: scopeDenied ? 404 : 503, json: { ok: false, message: scopeDenied ? '商品不存在或当前无权查看' : '读取失败' } })
          return route.fulfill({ json: { ok: true, item: state.items[id] } })
        }
        assert.equal(req.method(), 'PUT')
        const payload = req.postDataJSON()
        writes.push(payload)
        assert.deepEqual(Object.keys(payload).sort(), ['revision', 'name', 'shortName', 'status', 'commodityAttribute'].sort())
        if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay))
        if (state.fail) return route.fulfill({ status: state.fail, json: { ok: false, message: state.fail === 403 ? '当前无商品管理权限' : '保存失败' } })
        if (payload.revision !== state.items[id].revision) return route.fulfill({ status: 409, json: { ok: false, message: '商品已更新' } })
        state.items[id] = { ...state.items[id], ...payload, revision: `r${writes.length + 1}` }
        return route.fulfill({ json: { ok: true, item: state.items[id] } })
      }
      const endpoint = path.replace('/api/maijie-mall', '')
      let data = { items: [] }
      if (endpoint === '/auth/me') data = { id: 1, name: '隔离测试', roles: ['admin'], permissions: ['*'] }
      else if (endpoint === '/categories') data = [{ id: 1, name: domain, children: [{ id: 2, name: '讲台系列', children: [{ id: 3, name: '讲台' }] }] }]
      else if (endpoint === '/mall-price-preference') data = { price_type: 'market_reference', price_label: '媒体价格' }
      else if (endpoint === '/products') data = { items: cards, total: cards.length }
      else if (/^\/products\/\d+$/.test(endpoint)) data = cards.find(card => card.id === Number(endpoint.split('/').at(-1)))
      await route.fulfill({ json: { success: true, data } })
    })
    await page.goto(`${origin}/maijie-mall/#/mall`)
    await page.locator('.prod-card').first().waitFor().catch(async error => { console.error({ url: page.url(), errors, body: await page.locator('body').innerText() }); await page.screenshot({ path: join(output, 'failure.png'), fullPage: true }); throw error })
    const entry = page.locator('[data-ai-action="mall.commodity-attribute.edit"]')
    const dialog = page.getByRole('dialog', { name: '设置商品属性', exact: true })
    return { page, entry, dialog, state, writes, errors, archiveReads }
  }
  for (const width of [1440, 1024]) {
    const { page, entry, dialog, state, writes, errors } = await setup({ width })
    await entry.first().waitFor()
    const initialOrdinary = page.getByRole('button', { name: '设置商品属性：测试商品B，普通商品', exact: true })
    await initialOrdinary.waitFor()
    assert.equal(await entry.count(), 2)
    assert.equal(await page.locator('.prod-card').nth(2).getByRole('button', { name: /^设置商品属性：/ }).count(), 0)
    await page.screenshot({ path: join(output, `editable-cards-${width}.png`), fullPage: true })
    await initialOrdinary.press('Enter')
    await dialog.getByRole('radio', { name: '普通商品', exact: true }).waitFor()
    assert.equal(await dialog.getByRole('radio', { name: '普通商品', exact: true }).isChecked(), true)
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(writes.length, 0)
    await entry.first().focus()
    await entry.first().press('Enter')
    await dialog.getByRole('radio', { name: '明星商品', exact: true }).waitFor()
    await page.waitForFunction(() => document.activeElement?.value === '明星商品')
    assert.match(page.url(), /#\/mall$/)
    assert.equal(await dialog.getByRole('radio').count(), 5)
    await dialog.getByRole('radio', { name: '推荐商品', exact: true }).press('Space')
    await page.waitForTimeout(350) // Capture the settled Element Plus dialog.
    await page.screenshot({ path: join(output, `attribute-${width}.png`), fullPage: true })
    state.delay = 600
    await dialog.getByRole('button', { name: '保存', exact: true }).click()
    assert.equal(await dialog.getByRole('button', { name: '取消', exact: true }).isDisabled(), true)
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(writes.length, 1)
    assert.equal(state.items[68].commodityAttribute, '推荐商品')
    await entry.first().filter({ hasText: '推荐商品' }).waitFor()
    // Mall list remains stale on purpose; archive read must win after reload.
    await page.reload()
    await entry.first().filter({ hasText: '推荐商品' }).waitFor()
    await entry.first().click()
    await dialog.getByRole('radio', { name: '推荐商品', exact: true }).waitFor()
    await dialog.getByRole('radio', { name: '经济型商品', exact: true }).check()
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
    const confirm = page.getByRole('dialog', { name: '是否放弃修改', exact: true })
    await confirm.getByRole('button', { name: '继续编辑', exact: true }).click()
    await confirm.waitFor({ state: 'hidden' })
    assert.equal(await dialog.getByRole('radio', { name: '经济型商品', exact: true }).isChecked(), true)
    // Real AppLayout guard must receive the editor's dirty state.
    await page.evaluate(() => { window.location.hash = '#/projects' })
    const hostConfirm = page.getByRole('alertdialog', { name: '是否放弃修改', exact: true })
    await hostConfirm.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await dialog.isVisible(), true)
    await dialog.getByRole('button', { name: '保存', exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
    await entry.first().filter({ hasText: '经济型商品' }).waitFor()
    await entry.first().click()
    await dialog.getByRole('radio', { name: '普通商品', exact: true }).check()
    await dialog.getByRole('button', { name: '保存', exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
    const ordinary = page.getByRole('button', { name: '设置商品属性：测试商品A，普通商品', exact: true })
    await ordinary.waitFor()
    assert.equal(await entry.count(), 2)
    await page.screenshot({ path: join(output, `ordinary-cards-${width}.png`), fullPage: true })
    await page.reload()
    await ordinary.click()
    assert.equal(await dialog.getByRole('radio', { name: '普通商品', exact: true }).isChecked(), true)
    await dialog.getByRole('radio', { name: '明星商品', exact: true }).check()
    await dialog.getByRole('button', { name: '保存', exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
    await entry.first().filter({ hasText: '明星商品' }).waitFor()
    assert.equal(state.items[68].commodityAttribute, '明星商品')
    await page.reload()
    await entry.first().filter({ hasText: '明星商品' }).waitFor()
    await initialOrdinary.waitFor()
    assert.deepEqual(errors, [])
    results.push({ width, success: true, reload: true, keyboard: true, hostGuard: true, ordinaryEditable: true, editAgainAfterOrdinary: true })
    await page.close()
  }
  {
    const { page, entry, dialog, state, writes, errors } = await setup()
    await entry.first().click()
    await dialog.getByRole('radio', { name: '推荐商品', exact: true }).check()
    for (const failure of [500, 403]) {
      state.fail = failure
      await dialog.getByRole('button', { name: '保存', exact: true }).click()
      await dialog.getByRole('alert').waitFor()
      assert.equal(await dialog.getByRole('radio', { name: '推荐商品', exact: true }).isChecked(), true)
    }
    state.fail = 409
    await dialog.getByRole('button', { name: '保存', exact: true }).click()
    await dialog.getByText('商品已发生变化，当前选择已保留。请重新加载后核对再保存。').waitFor()
    assert.equal(await dialog.getByRole('button', { name: '保存', exact: true }).isDisabled(), true)
    const count = writes.length
    await page.waitForTimeout(200)
    assert.equal(writes.length, count)
    await dialog.getByRole('button', { name: '重新加载', exact: true }).click()
    await page.getByRole('dialog', { name: '是否放弃修改', exact: true }).getByRole('button', { name: '放弃退出', exact: true }).click()
    await dialog.getByRole('radio', { name: '明星商品', exact: true }).waitFor()
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    await page.waitForFunction(() => document.activeElement?.getAttribute('data-ai-action') === 'mall.commodity-attribute.edit')
    state.readFail = true
    await entry.first().click()
    await dialog.getByRole('alert').waitFor()
    assert.equal(await dialog.getByRole('button', { name: '保存', exact: true }).isDisabled(), true)
    state.readFail = false
    await dialog.getByRole('button', { name: '重新加载', exact: true }).click()
    await dialog.getByRole('radio', { name: '明星商品', exact: true }).waitFor()
    assert.deepEqual(errors, [])
    results.push({ errorsAndConflict: true, readRetry: true, focus: true })
    await page.close()
  }
  for (const width of [1440, 1024]) {
    const { page, entry, dialog, state, writes, errors } = await setup({ width, partner: true })
    const choices = ['主推', '次推', '备选', '待评估']
    for (const choice of choices) {
      await entry.first().click()
      assert.deepEqual(await dialog.getByRole('radio').evaluateAll(inputs => inputs.map(input => input.value)), choices)
      await dialog.getByRole('radio', { name: choice, exact: true }).check()
      if (choice === '主推') await page.screenshot({ path: join(output, `partner-${width}.png`), fullPage: true })
      await dialog.getByRole('button', { name: '保存', exact: true }).click()
      await dialog.waitFor({ state: 'hidden' })
      assert.equal(state.items[68].commodityAttribute, choice)
      await entry.first().filter({ hasText: choice }).waitFor()
      await page.reload()
      await entry.first().filter({ hasText: choice }).waitFor()
    }
    assert.equal(writes.length, 4)
    assert.deepEqual(errors, [])
    results.push({ width, partner: true, fourOptionsPersistAndReload: true })
    await page.close()
  }
  {
    const { page, entry, dialog, writes, errors } = await setup({ partner: true, legacyBackend: true })
    await entry.first().waitFor()
    await entry.first().click()
    await dialog.getByText('合作设备的新选项待发布后可保存，当前仅预览。').waitFor()
    assert.equal(await dialog.getByRole('button', { name: '保存', exact: true }).isDisabled(), true)
    assert.equal(writes.length, 0)
    assert.deepEqual(errors, [])
    results.push({ legacyBackend: true, ordinaryEditable: true, pendingSaveBlocked: true, noWrites: true })
    await page.close()
  }
  for (const options of [{ editable: false }, { scopeDenied: true }, { permissionFailure: true }, { width: 390 }]) {
    const { page, entry, errors, writes, archiveReads } = await setup(options)
    await page.waitForTimeout(400)
    assert.equal(await entry.count(), 0)
    assert.equal(await page.locator('.prod-card').nth(1).locator('.prod-image-tags').count(), 0)
    assert.equal(writes.length, 0)
    if (options.width === 390) assert.equal(archiveReads.length, 0)
    assert.deepEqual(errors, [])
    await page.screenshot({ path: join(output, `readonly-${JSON.stringify(options).replace(/[^a-z0-9]/gi, '')}.png`), fullPage: true })
    results.push({ ...options, noEdit: true })
    await page.close()
  }
  await writeFile(join(output, 'result.json'), JSON.stringify({ origin, mockedApi: true, results }, null, 2))
  console.log(`商品属性浏览器回归通过：${results.length} 组；证据 ${output}`)
} finally {
  await browser?.close()
  await server?.close()
  await rm(cacheDir, { recursive: true, force: true })
}
