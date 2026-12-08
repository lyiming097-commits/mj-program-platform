import assert from 'node:assert/strict'
import { mkdtemp, rm, mkdir } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-category-test-'))
const server = process.env.TARGET_URL ? null : await createServer({ root, cacheDir, server: { host: '127.0.0.1', port: 0, hmr: false, watch: null } })
let browser
try {
  if (server) await server.listen()
  const url = process.env.TARGET_URL || `http://127.0.0.1:${server.httpServer.address().port}/maijie-mall/`
  browser = await chromium.launch({ headless: true })
  for (const width of [1440, 1024]) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    page.setDefaultTimeout(15000)
    const fourth = width === 1440
    const scopeLabel = fourth ? '教育 / 智能讲台系列 / 讲台产品 / 移动式' : '教育 / 智能讲台系列'
    let rows = [], creates = [], sequences = [], uploads = 0
    let optionsFail = true, createFail = false, uploadFail = true, holdCreate = false, releaseCreate
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname
      if (!path.startsWith('/api/')) return route.continue()
      const method = route.request().method()
      let data = [], status = 200
      if (path === '/api/auth/session/validate') return route.fulfill({ json: { ok: true, userId: 'test-user', name: '测试用户', sessionId: 'browser-test', knownEmployee: true } })
      if (path === '/api/maijie-mall/auth/me') data = { id: 1, name: '测试用户', permissions: ['mall.menu'], roles: [] }
      else if (path.endsWith('/product-requirements/overview')) data = { items: rows, total: rows.length }
      else if (path.endsWith('/product-requirements/scope-options')) {
        if (optionsFail) return route.fulfill({ status: 503, json: { success: false, message: '分类服务暂不可用' } })
        data = { fourthLevelProposals: fourth, taxonomy: [{ productDomain: '教育', categoryA: '智能讲台系列', categoryB: '讲台产品', levelFour: '默认分类', productCount: 3 }, { productDomain: '教育', categoryA: '智能讲台系列', categoryB: '讲台产品', levelFour: '无商品子类', productCount: 0 }, { levelFour: '移动式', productCount: 1, productDomain: '教育', categoryA: '智能讲台系列', categoryB: '讲台产品' }, { productDomain: '办公', categoryA: '智能讲台系列', categoryB: '办公讲台', levelFour: '移动式', productCount: 1 }], products: [{ product_archive_id: 101, name: '测试讲台', model: 'TEST-101' }] }
      } else if (path.endsWith('/product-feedback/title-sequence')) {
        sequences.push(route.request().postDataJSON()); data = { dateCode: '261022', sequence: 1 }
      } else if (path.endsWith('/product-requirements') && method === 'POST') {
        const payload = route.request().postDataJSON(); creates.push(payload)
        if (createFail) return route.fulfill({ status: 409, json: { success: false, code: 'REQUIREMENT_PRODUCT_SCOPE_INVALID', message: '分类已变更，请重新选择' } })
        if (holdCreate) await new Promise(resolve => { releaseCreate = resolve })
        data = { ...payload, requirementId: creates.length, requirementNo: `R-${creates.length}`, stage: '待审核', createdByUserId: 'test-user', createdByName: '测试用户', createdAt: '2026-10-22T01:00:00Z', attachments: [], product: { productDomain: payload.productDomain, categoryA: payload.categoryA, categoryB: payload.categoryB, levelFour: payload.levelFour }, mallProductName: payload.categoryA ? [payload.productDomain, payload.categoryA, payload.categoryB, payload.levelFour].filter(Boolean).join(' / ') : '测试讲台' }
        rows.unshift(data)
      } else if (/\/attachments$/.test(path)) {
        uploads += 1
        if (uploadFail) return route.fulfill({ status: 503, json: { success: false, message: '附件上传暂不可用' } })
        data = { id: 1, name: 'test.txt' }
      } else if (path.endsWith('/products')) data = { items: [], total: 0 }
      else if (path.includes('suggestions')) data = { items: [], total: 0 }
      await route.fulfill({ status, json: { success: true, data } })
    })
    await page.goto(`${url}#/product-proposals`)
    const add = page.getByRole('button', { name: '新增提议', exact: true })
    await add.waitFor().catch(async error => { console.log('Load failure:', page.url(), errors, (await page.locator('body').innerText()).slice(0,1500)); throw error })
    const tabBounds = await page.getByRole('navigation', { name: '产品提议范围' }).boundingBox()
    const addBounds = await add.boundingBox()
    assert.ok(addBounds.x > tabBounds.x + tabBounds.width && Math.abs(addBounds.y - tabBounds.y) < 6)
    await add.click()
    let dialog = page.getByRole('dialog', { name: '新增提议', exact: true })
    await dialog.getByText('分类服务暂不可用', { exact: false }).waitFor()
    optionsFail = false
    await dialog.getByRole('button', { name: '重新加载范围' }).click()
    const picker = page.getByRole('combobox', { name: '产品分类', exact: true })
    await picker.click()
    await picker.fill('讲台系列')
    assert.equal(await page.getByRole('option', { name: /默认分类|无商品子类/ }).count(), 0)
    await page.getByRole('option', { name: scopeLabel, exact: true }).click()
    await dialog.getByLabel('需求描述', { exact: false }).fill('讲台系列均存在桌面连接松动的问题')
    await dialog.getByLabel('预期结果', { exact: true }).fill('统一加固连接结构')
    // Scope switching retains the proposal content.
    await dialog.getByLabel('按具体产品', { exact: true }).check()
    assert.equal(await dialog.getByLabel('需求描述', { exact: false }).inputValue(), '讲台系列均存在桌面连接松动的问题')
    await dialog.getByLabel('按分类', { exact: true }).check()
    await picker.click()
    await page.getByRole('option', { name: scopeLabel, exact: true }).click()
    await page.keyboard.press('Escape')
    await page.getByRole('heading', { name: '是否放弃修改', exact: true }).waitFor()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await dialog.getByLabel('预期结果', { exact: true }).inputValue(), '统一加固连接结构')
    // Parent router and browser refresh protect the same draft.
    await page.locator('.platform-sidebar').getByRole('button', { name: '迈杰商城', exact: true }).dispatchEvent('click')
    await page.getByRole('heading', { name: '是否放弃修改', exact: true }).waitFor()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.match(page.url(), /product-proposals/)
    assert.equal(await page.evaluate(() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented }), true)
    // Complete backdrop click asks; a cross-boundary drag does not.
    const box = await page.locator('.platform-detail-drawer-panel').boundingBox()
    await page.mouse.move(box.x + 25, box.y + 30); await page.mouse.down(); await page.mouse.move(10, 300); await page.mouse.up()
    assert.equal(await page.getByRole('heading', { name: '是否放弃修改', exact: true }).count(), 0)
    await dialog.locator('input[type=file]').setInputFiles({ name: 'test.txt', mimeType: 'text/plain', buffer: Buffer.from('test attachment') })
    holdCreate = true
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await page.waitForFunction(() => document.querySelector('.requirement-create-footer button')?.disabled)
    await page.keyboard.press('Escape')
    assert.equal(await dialog.isVisible(), true)
    while (!releaseCreate) await new Promise(resolve => setTimeout(resolve, 20))
    holdCreate = false; releaseCreate()
    await dialog.getByRole('alert').getByText('附件上传暂不可用').waitFor()
    assert.equal(creates.length, 1)
    assert.equal(creates[0].productScopeLevel, fourth ? 'levelFour' : 'categoryA')
    if (fourth) assert.equal(creates[0].levelFour, '移动式')
    assert.equal(creates[0].categoryA, '智能讲台系列')
    assert.equal(creates[0].sourceId, 'product-category-proposals')
    assert.equal(creates[0].productArchiveId, undefined)
    assert.ok(sequences.some(row => row.productScopeLevel === (fourth ? 'levelFour' : 'categoryA')))
    assert.equal(await dialog.getByLabel('需求描述', { exact: false }).isDisabled(), true)
    uploadFail = false
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
    await page.getByText('提议已提交，等待审核', { exact: true }).waitFor()
    assert.equal(creates.length, 1)
    assert.equal(uploads, 2)
    await page.getByRole('button', { name: /查看提议：/ }).click()
    await page.getByRole('dialog').getByText('对应分类', { exact: true }).waitFor()
    await page.keyboard.press('Escape')
    // Explicit server validation rejection permits correction and a fresh request.
    await add.click()
    dialog = page.getByRole('dialog', { name: '新增提议', exact: true })
    await picker.click(); await page.getByRole('option', { name: scopeLabel, exact: true }).click()
    await dialog.getByLabel('需求描述', { exact: false }).fill('验证分类变更后的重试')
    createFail = true
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await dialog.getByRole('alert').getByText('分类已变更，请重新选择').waitFor()
    assert.equal(await dialog.getByLabel('需求描述', { exact: false }).isDisabled(), false)
    createFail = false
    await dialog.getByLabel('按具体产品', { exact: true }).check()
    await dialog.getByRole('combobox', { name: '具体产品', exact: true }).click()
    await page.getByRole('option', { name: '测试讲台 · TEST-101', exact: true }).click()
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(creates.at(-1).productArchiveId, 101)
    assert.equal(creates.at(-1).productScopeLevel, undefined)
    assert.notEqual(creates.at(-1).idempotencyKey, creates.at(-2).idempotencyKey)
    // Discard via host navigation clears KeepAlive state.
    await add.click()
    await dialog.getByLabel('需求描述', { exact: false }).fill('离开前的草稿')
    await page.locator('.platform-sidebar').getByRole('button', { name: '迈杰商城', exact: true }).dispatchEvent('click')
    await page.getByRole('button', { name: '确认放弃', exact: true }).click()
    await page.waitForURL(/#\/mall$/)
    await page.locator('.platform-sidebar').getByRole('button', { name: '产品提议', exact: true }).click()
    await add.click()
    assert.equal(await dialog.getByLabel('需求描述', { exact: false }).inputValue(), '')
    await dialog.getByRole('button', { name: '关闭新增提议' }).click()
    await dialog.waitFor({ state: 'hidden' })
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false)
    if (process.env.SCREENSHOT_DIR) {
      await mkdir(process.env.SCREENSHOT_DIR, { recursive: true })
      await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `category-proposals-${width}.png`), fullPage: true })
      await add.click(); await picker.click(); await page.getByRole('option', { name: scopeLabel, exact: true }).click()
      await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `category-create-${width}.png`), fullPage: true })
    }
    assert.deepEqual(errors, [])
    await page.close()
    console.log(`Category/product creation, retries, attachments and draft guards passed at ${width}px`)
  }
} finally { await browser?.close(); await server?.close(); await rm(cacheDir, { recursive: true, force: true }) }
