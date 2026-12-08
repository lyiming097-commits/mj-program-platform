import assert from 'node:assert/strict'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(process.env.MALL_TEST_CACHE_ROOT || tmpdir(), 'mall-series-proposals-'))
const fixtureId = '/__series-proposals.js'
const fixture = `
import { createApp, h } from 'vue';
import { createPinia } from 'pinia';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import * as icons from '@element-plus/icons-vue';
import 'element-plus/dist/index.css'; import '/src/styles.css';
import MallHome from '/src/pages/MallHome.vue';
const router = createRouter({ history: createMemoryHistory(), routes: [{path:'/mall',component:MallHome}] });
await router.push('/mall?category_id=3'); await router.isReady();
window.__formState = {}; window.__router = router;
const app = createApp({render:()=>h(MallHome, { ref: value => window.__mall = value,
 onDirtyChange: value => window.__formState.dirty = value, onBusyChange: value => window.__formState.busy = value })});
for (const [name, icon] of Object.entries(icons)) app.component(name, icon);
app.use(createPinia()).use(router).use(ElementPlus).mount('#app');
`
const scope = { sourceId: 'product-category-proposals', productScopeLevel: 'categoryB', productDomain: '自制设备', categoryA: '智能讲台系列产品', categoryB: '讲台系列产品' }
const category = (id, name, children = []) => ({ id, name, children, is_source: true, product_count: 1 })
const categories = [category(1, scope.productDomain, [category(2, scope.categoryA, [category(3, scope.categoryB, [category(5, '移动式')]), category(4, '演讲台系列产品', [category(6, '移动式')])])])]
const product = { id: 101, product_archive_id: 1001, name: '测试尊享款讲台', guide_price: 10000, display_price: 10000, category_path: [scope.productDomain, scope.categoryA, scope.categoryB] }
const record = (id, stage = '待审核', changes = {}) => ({
  requirementId: id, productArchiveId: null, productScopeLevel: 'categoryB', sourceId: scope.sourceId,
  title: `系列提议${id}-261104-01`, description: `系列提议${id}`, stage, createdByUserId: 'mine', createdByName: '测试用户',
  createdAt: '2026-11-04T01:00:00Z', product: { productDomain: scope.productDomain, categoryA: scope.categoryA, categoryB: scope.categoryB }, attachments: [], ...changes,
})
const server = await createServer({ root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null }, plugins: [{
  name: 'series-proposals-fixture', resolveId: id => id === fixtureId ? id : null, load: id => id === fixtureId ? fixture : null,
  configureServer(vite) { vite.middlewares.use((req, res, next) => {
    if (req.url !== '/__series-proposals') return next()
    res.setHeader('Content-Type', 'text/html'); res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
  }) },
}] })
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__series-proposals`
  for (const width of [1440, 1024, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    page.setDefaultTimeout(12000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    const rows = [record(1), record(2, '开发中'), record(3, '已完成'), record(4, '已驳回', { rejectionReason: '请补充说明' }),
      record(5, '待审核', { product: { ...record(1).product, categoryB: '演讲台系列产品' } }),
      record(6, '待审核', { product: { ...record(1).product, productDomain: '合作设备' } }),
      record(7, '待审核', { productArchiveId: 1001, productScopeLevel: 'product', title: '具体产品提议', description: '具体产品提议' })]
    rows.push(record(8, '待审核', { productScopeLevel: 'levelFour', product: { ...record(1).product, levelFour: '移动式' } }),
      record(9, '待审核', { productScopeLevel: 'levelFour', product: { ...record(5).product, categoryB: '演讲台系列产品', levelFour: '移动式' } }))
    rows.push(record(20, '待审核', { productScopeLevel: 'productDomain', product: { productDomain: scope.productDomain } }),
      record(21, '开发中', { productScopeLevel: 'categoryA', product: { productDomain: scope.productDomain, categoryA: scope.categoryA } }),
      record(22, '待审核', { productScopeLevel: 'categoryA', product: { productDomain: '合作设备', categoryA: scope.categoryA } }))
    const creates = [], titles = [], attachmentPosts = []
    let failCount = false, failCreate = true, failAttachment = true
    let nextRequirementId = 100
    await page.route('**/api/maijie-mall/**', async route => {
      const request = route.request(), parsed = new URL(request.url()), path = parsed.pathname
      const reply = data => route.fulfill({ json: { success: true, data } })
      const fail = message => route.fulfill({ status: 503, json: { success: false, message } })
      if (path.endsWith('/product-requirements/scope-options')) return reply({ fourthLevelProposals: true })
      if (path.endsWith('/categories')) return reply(categories)
      if (path.endsWith('/products')) return reply({ items: [product], total: 1 })
      if (path.endsWith('/mall-price-preference')) return reply({ price_type: 'market_reference', price_label: '媒体价格' })
      if (path.endsWith('/cart-items')) return reply({ total_count: 0 })
      if (path.endsWith('/product-requirements/status-records')) return reply({ items: [{ sourceId: 'product-card:archive-product:1001', stage: '待审核' }] })
      if (path.endsWith('/product-feedback/title-sequence')) { titles.push(request.postDataJSON()); return reply({ dateCode: '261104', sequence: 1 }) }
      if (path.endsWith('/product-requirements')) {
        if (request.method() === 'POST') {
          creates.push(request.postDataJSON())
          if (failCreate) { failCreate = false; return fail('测试提交失败') }
          const payload = request.postDataJSON()
          const requirementId = nextRequirementId++
          rows.push(record(requirementId, '待审核', { title: payload.title, description: payload.description,
            productScopeLevel: payload.productScopeLevel, product: {
              productDomain: payload.productDomain, categoryA: payload.categoryA || '',
              categoryB: payload.categoryB || '', levelFour: payload.levelFour || '',
            } }))
          return reply({ requirementId, stage: '待审核' })
        }
        if (failCount && parsed.searchParams.get('productScopeLevel')) return fail('测试计数加载失败')
        if (parsed.searchParams.get('productArchiveIds')) return reply({ items: rows.filter(row => row.productArchiveId === 1001) })
        // Deliberately emulate the deployed API without series query filtering.
        return reply({ items: rows.filter(row => parsed.searchParams.get('scope') === 'mine' || row.stage !== '已驳回') })
      }
      if (path.endsWith('/100/attachments')) {
        attachmentPosts.push(request.postData())
        if (failAttachment) { failAttachment = false; return fail('测试附件失败') }
        return reply({ attachmentId: 1 })
      }
      if (path.endsWith('/4/resubmit')) {
        rows.find(row => row.requirementId === 4).stage = '待审核'
        assert.equal(parsed.searchParams.get('sourceId'), scope.sourceId)
        assert.equal(parsed.searchParams.get('productArchiveIds'), '')
        return reply({ requirementId: 4, stage: '待审核' })
      }
      if (path.endsWith('/4')) return reply(rows.find(row => row.requirementId === 4))
      if (path.endsWith('/100') && request.method() === 'DELETE') {
        assert.equal(parsed.searchParams.get('sourceId'), scope.sourceId)
        assert.equal(parsed.searchParams.get('productArchiveIds'), '')
        rows.splice(rows.findIndex(row => row.requirementId === 100), 1)
        return reply({ requirementId: 100, deleted: true })
      }
      return reply({ items: [], total: 0 })
    })
    await page.goto(url)
    await page.getByRole('heading', { name: scope.categoryB, exact: true }).waitFor()
    if (width === 390) {
      assert.equal(await page.locator('[data-ai-action="mall.series.feedback.open"]').count(), 0)
      assert.equal(await page.locator('[data-ai-action="mall.product.feedback.open"]').count(), 1)
      await page.close(); continue
    }
    const seriesButton = page.getByRole('button', { name: `对产品系列“${scope.categoryB}”提议`, exact: true })
    const count = value => page.getByRole('button', { name: `查看产品系列“${scope.categoryB}”的 ${value} 个待接受或正在处理的提议`, exact: true })
    const dialog = page.getByRole('dialog').filter({ has: page.getByRole('tablist', { name: /提议范围$/ }) })
    const categoryButton = name => page.getByRole('button', { name: `对“${name}”提议`, exact: true })
    const categoryCount = (name, value) => page.getByRole('button', { name: `查看“${name}”的 ${value} 个待接受或正在处理的提议`, exact: true })
    const sidebar = page.getByRole('complementary', { name: '商品分类筛选' })
    await page.getByRole('button', { name: scope.productDomain, exact: true }).click()
    await page.getByRole('heading', { name: scope.productDomain, exact: true }).waitFor()
    await categoryCount(scope.productDomain, 1).waitFor()
    if (process.env.SCREENSHOT_DIR) {
      await mkdir(process.env.SCREENSHOT_DIR, { recursive: true })
      await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `domain-heading-${width}.png`), fullPage: true })
    }
    await categoryButton(scope.productDomain).click()
    await dialog.getByText('对应分类', { exact: true }).waitFor()
    assert.equal(await dialog.locator('.selected-product-line strong').textContent(), scope.productDomain)
    assert.equal(await dialog.locator('.selected-product-line small').count(), 0)
    await dialog.getByRole('button', { name: 'Close this dialog', exact: true }).click()
    await sidebar.getByRole('button', { name: scope.categoryA, exact: true }).click()
    await page.getByRole('heading', { name: scope.categoryA, exact: true }).waitFor()
    await categoryCount(scope.categoryA, 1).waitFor()
    if (process.env.SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `second-heading-${width}.png`), fullPage: true })
    await categoryButton(scope.categoryA).click()
    await dialog.getByText('对应分类', { exact: true }).waitFor()
    assert.equal(await dialog.locator('.selected-product-line strong').textContent(), scope.categoryA)
    assert.equal(await dialog.locator('.selected-product-line small').textContent(), scope.productDomain)
    await dialog.getByRole('button', { name: 'Close this dialog', exact: true }).click()
    await sidebar.getByRole('button', { name: new RegExp('^' + scope.categoryB) }).click()
    await count(2).waitFor()
    await count(2).click()
    await dialog.getByRole('tab', { name: '全部提议 3', exact: true }).waitFor()
    assert.equal(await dialog.getByText('具体产品提议', { exact: true }).count(), 0)
    assert.equal(await dialog.getByText('系列提议5-261104-01', { exact: true }).count(), 0)
    await dialog.getByRole('tab', { name: '我要提议', exact: true }).click()
    await dialog.getByText('对应产品系列', { exact: true }).waitFor()
    assert.equal(await dialog.getByRole('radiogroup', { name: '选择具体产品' }).count(), 0)
    assert.equal(await dialog.getByText('对应产品', { exact: true }).count(), 0)
    if (process.env.SCREENSHOT_DIR) {
      await mkdir(process.env.SCREENSHOT_DIR, { recursive: true })
      await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `series-form-${width}.png`), fullPage: true })
    }
    await dialog.getByLabel('需求描述').fill('全系列讲台增加走线空间')
    await page.waitForFunction(() => window.__formState.dirty === true)
    await dialog.getByRole('button', { name: '取消', exact: true }).click()
    const confirm = page.getByRole('dialog').filter({ hasText: '放弃未提交内容' })
    await confirm.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await dialog.getByLabel('需求描述').inputValue(), '全系列讲台增加走线空间')
    await dialog.locator('input[type=file]').setInputFiles({ name: 'series.txt', mimeType: 'text/plain', buffer: Buffer.from('series attachment') })
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await dialog.getByRole('alert').getByText('测试提交失败').waitFor()
    assert.equal(await dialog.getByLabel('需求描述').inputValue(), '全系列讲台增加走线空间')
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await dialog.getByRole('alert').getByText('测试附件失败').waitFor()
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await dialog.getByRole('tab', { name: '我的提议 5', exact: true }).waitFor()
    assert.equal(creates.length, 2, 'attachment retry must not recreate a requirement')
    assert.equal(creates[0].idempotencyKey, creates[1].idempotencyKey)
    assert.equal(attachmentPosts.length, 2)
    for (const payload of creates) {
      for (const [key, value] of Object.entries(scope)) assert.equal(payload[key], value)
      assert.equal(Object.hasOwn(payload, 'productArchiveId'), false)
    }
    for (const payload of titles) {
      assert.equal(payload.productScopeLevel, 'categoryB')
      assert.equal(payload.categoryB, scope.categoryB)
      assert.equal(Object.hasOwn(payload, 'productArchiveId'), false)
    }
    await dialog.getByRole('tab', { name: '我的提议 5', exact: true }).click()
    await dialog.getByRole('tab', { name: '已驳回 1', exact: true }).click()
    await dialog.getByRole('button', { name: /系列提议4/ }).click()
    await dialog.getByRole('button', { name: '修改并重新提交', exact: true }).click()
    const resubmitPanel = dialog.getByRole('tabpanel', { name: '修改已驳回提议', exact: true })
    await resubmitPanel.getByText('对应产品系列', { exact: true }).waitFor()
    await resubmitPanel.getByLabel('需求描述').fill('补充系列使用说明')
    await resubmitPanel.getByRole('button', { name: /重新提交/ }).click()
    await dialog.getByRole('tab', { name: '我的提议 5', exact: true }).waitFor()
    await dialog.getByRole('button', { name: /全系列讲台增加走线空间/ }).click()
    await dialog.getByRole('button', { name: '删除', exact: true }).click()
    await page.getByRole('dialog', { name: '删除提议', exact: true }).getByRole('button', { name: '删除', exact: true }).click()
    await dialog.getByRole('tab', { name: '我的提议 4', exact: true }).waitFor()
    await dialog.getByRole('button', { name: 'Close this dialog', exact: true }).click()
    await count(3).waitFor()
    await seriesButton.focus()
    await page.keyboard.press('Enter')
    await dialog.getByText('对应产品系列', { exact: true }).waitFor()
    await dialog.getByLabel('需求描述').fill('离开前的系列草稿')
    await page.waitForFunction(() => window.__formState.dirty === true)
    assert.equal(await page.evaluate(() => {
      const event = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(event)
      return event.defaultPrevented
    }), true)
    await page.evaluate(() => window.__mall.discard())
    await dialog.waitFor({ state: 'hidden' })
    await page.waitForFunction(() => window.__formState.dirty === false)
    await page.getByRole('button', { name: '演讲台系列产品 1', exact: true }).click()
    await page.getByRole('button', { name: '查看产品系列“演讲台系列产品”的 1 个待接受或正在处理的提议', exact: true }).waitFor()
    await page.getByRole('complementary', { name: '商品分类筛选' }).getByRole('button', { name: /^讲台系列产品/ }).click()
    await count(3).waitFor()
    failCount = true
    await page.evaluate(() => window.dispatchEvent(new Event('focus')))
    await page.getByRole('button', { name: '数量加载失败，重试', exact: true }).waitFor()
    failCount = false
    await page.getByRole('button', { name: '数量加载失败，重试', exact: true }).click()
    await count(3).waitFor()
    if (process.env.SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `series-heading-${width}.png`), fullPage: true })
    await page.getByRole('group', { name: scope.categoryB + '的子分类' }).getByRole('button', { name: /^移动式/ }).click()
    await page.getByRole('button', { name: '查看“移动式”的 1 个待接受或正在处理的提议' }).waitFor()
    await page.getByRole('button', { name: '对“移动式”提议' }).click()
    await dialog.getByText('对应分类', { exact: true }).waitFor()
    await dialog.getByLabel('需求描述').fill('只改进当前四级分类')
    if (process.env.SCREENSHOT_DIR) await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `fourth-home-form-${width}.png`) })
    await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
    await page.waitForFunction(() => window.__formState.dirty === false)
    assert.equal(creates.at(-1).levelFour, '移动式')
    assert.equal(creates.at(-1).categoryB, scope.categoryB)
    assert.equal(creates.at(-1).productScopeLevel, 'levelFour')
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    await page.locator('[data-ai-action="mall.product.feedback.open"]').click()
    await dialog.getByText('对应产品', { exact: true }).waitFor()
    assert.equal(await dialog.getByText('对应产品系列', { exact: true }).count(), 0)
    await dialog.getByRole('button', { name: 'Close this dialog', exact: true }).click()
    for (const target of [
      { name: scope.productDomain, level: 'productDomain', path: [scope.productDomain] },
      { name: scope.categoryA, level: 'categoryA', path: [scope.productDomain, scope.categoryA] },
    ]) {
      if (target.level === 'productDomain') await page.getByRole('button', { name: target.name, exact: true }).click()
      else await sidebar.getByRole('button', { name: target.name, exact: true }).click()
      await categoryCount(target.name, 1).waitFor()
      await categoryButton(target.name).click()
      await dialog.getByLabel('需求描述').fill(`只改进${target.name}这一分类`)
      await dialog.getByRole('button', { name: '提交提议', exact: true }).click()
      await page.waitForFunction(() => window.__formState.dirty === false)
      const payload = creates.at(-1)
      assert.equal(payload.productScopeLevel, target.level)
      assert.equal(payload.productDomain, scope.productDomain)
      assert.equal(Boolean(payload.categoryA), target.level === 'categoryA')
      assert.equal(Boolean(payload.categoryB), false)
      assert.equal(Boolean(payload.levelFour), false)
      assert.equal(Object.hasOwn(payload, 'productArchiveId'), false)
      await dialog.getByRole('button', { name: 'Close this dialog', exact: true }).click()
      await categoryCount(target.name, 2).waitFor()
    }
    await sidebar.getByRole('button', { name: new RegExp('^' + scope.categoryB) }).click()
    await count(3).waitFor()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false)
    assert.deepEqual(errors, [])
    await page.close()
  }
  console.log('分类提议检查通过：一级至四级入口、固定分类及祖先路径、父子与同名分类独立统计、各级创建及数量刷新、失败/附件续传、驳回重提与删除、键盘入口、草稿保护、失败重试、商品入口和手机回归')
} finally {
  await browser?.close(); await server.close(); await rm(cacheDir, { recursive: true, force: true })
}
