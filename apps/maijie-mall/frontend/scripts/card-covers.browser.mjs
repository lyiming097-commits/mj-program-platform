import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { createServer as createNetServer } from 'node:net'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const appRoot = resolve(root, '..')
const output = process.env.MALL_TEST_OUTPUT || '/tmp/mall-card-covers'
await mkdir(output, { recursive: true })
const temp = await mkdtemp(join(tmpdir(), 'mall-card-covers-'))
const portServer = createNetServer()
await new Promise(resolve => portServer.listen(0, '127.0.0.1', resolve))
const port = portServer.address().port
await new Promise(resolve => portServer.close(resolve))
const fixturePath = join(root, 'scripts/card-covers-fixture.py')
const containerName = `mall-cover-test-${process.pid}`
const useDocker = !process.env.MALL_TEST_PYTHON
const backend = useDocker
  ? spawn('docker', ['run', '--rm', '--name', containerName,
    '-p', `127.0.0.1:${port}:8000`, '--read-only', '--tmpfs', '/tmp',
    '-v', `${appRoot}/backend:/app:ro`, '-v', `${dirname(fixturePath)}:/fixtures:ro`,
    ...(process.env.OLEFILE_WHEEL ? ['-v', `${resolve(process.env.OLEFILE_WHEEL)}:/deps/olefile.whl:ro`, '-e', 'PYTHONPATH=/deps/olefile.whl'] : []),
    '-e', 'DB_ENGINE=sqlite', '-e', 'SQLITE_NAME=:memory:', '--entrypoint', 'python',
    process.env.MALL_TEST_IMAGE || 'mj_program/maijie-mall-backend:server', '/fixtures/card-covers-fixture.py'])
  : spawn(process.env.MALL_TEST_PYTHON, [fixturePath], { cwd: join(appRoot, 'backend'),
    env: { ...process.env, COVER_FIXTURE_PORT: String(port), SQLITE_NAME: ':memory:', DB_ENGINE: 'sqlite' } })
let backendLog = ''
backend.stdout.on('data', data => { backendLog += data })
backend.stderr.on('data', data => { backendLog += data })
const backendReady = new Promise((resolve, reject) => {
  const timeout = setTimeout(() => reject(new Error(`Fixture timeout: ${backendLog}`)), 60000)
  backend.stdout.on('data', () => { if (backendLog.includes('CARD_COVER_FIXTURE_READY')) { clearTimeout(timeout); resolve() } })
  backend.once('exit', code => { clearTimeout(timeout); reject(new Error(`Fixture exited ${code}: ${backendLog}`)) })
})
backendReady.catch(() => {})
const apiOrigin = `http://127.0.0.1:${port}`
const fixtureId = '/__card-covers.js'
const fixture = `
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import ElementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import ProductDetail from '/src/pages/ProductDetail.vue'
import MallHome from '/src/pages/MallHome.vue'
import RouteDrawer from '/src/components/RouteDrawer.vue'
import { useAuthStore } from '/src/stores/auth'
const params = new URLSearchParams(location.search)
const Detail = { render: () => h(RouteDrawer, { title: '商品详情', size: '86%', onClose: () => router.push('/mall') }, () => h(ProductDetail, { embedded: true })) }
const router = createRouter({ history: createMemoryHistory(), routes: [
  { path: '/mall', component: MallHome },
  { path: '/product/:id', component: Detail },
] })
await router.push(params.get('view') === 'detail' ? '/product/' + (params.get('id') || '103') : '/mall')
await router.isReady()
const pinia = createPinia()
const app = createApp({ render: () => h(RouterView) })
for (const [name, icon] of Object.entries(icons)) app.component(name, icon)
app.use(pinia).use(router).use(ElementPlus)
useAuthStore().user = { user_id: params.has('reader') ? 'cover-reader' : 'cover-admin', permissions: params.has('reader') ? [] : ['*'] }
app.mount('#app')
`
const server = await createServer({ root, cacheDir: join(temp, 'vite'), base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{ name: 'card-covers-fixture', resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req, res, next) => {
      if (!req.url?.startsWith('/__card-covers')) return next()
      if (req.url.startsWith(fixtureId)) return next()
      res.setHeader('Content-Type', 'text/html')
      res.end('<meta name="viewport" content="width=device-width, initial-scale=1"><div id="app" style="padding:16px;max-width:1400px;margin:auto"></div><script type="module" src="' + fixtureId + '"></script>')
    }) },
  }],
})
let browser
const results = []
async function state() { return (await fetch(apiOrigin + '/__state')).json() }
async function reset() { await fetch(apiOrigin + '/__reset', { method: 'POST' }) }
try {
  await backendReady
  await server.listen()
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open({ width = 1440, height = 960, view = 'mall', reader = false, old = false, id = 103 } = {}) {
    const context = await browser.newContext({ viewport: { width, height } })
    const page = await context.newPage()
    page.setDefaultTimeout(12000)
    const test = { page, context, errors: [], requests: [], writes: [], fail: false, pause: null }
    page.on('pageerror', error => test.errors.push(error.message))
    page.on('console', message => { if (message.type() === 'error') console.error(message.text()) })
    page.on('requestfailed', request => console.error(request.url(), request.failure()?.errorText))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const request = route.request(), url = new URL(request.url())
      if (!url.pathname.startsWith('/api/')) return route.continue()
      test.requests.push(url.pathname)
      if (request.method() === 'PUT') {
        test.writes.push(request.postDataJSON())
        if (test.pause) await test.pause
        if (test.fail) return route.fulfill({ status: 502, json: { success: false, message: '隔离测试：保存失败', code: 'TEST_FAILURE' } })
      }
      const response = await fetch(apiOrigin + url.pathname + url.search, {
        method: request.method(), headers: { 'Content-Type': 'application/json', ...(reader ? { 'X-Test-Reader': '1' } : {}) },
        ...(request.method() === 'GET' ? {} : { body: request.postData() }),
      }).catch(error => { test.errors.push(`${url.pathname}: ${error.message}`); return null })
      if (!response) return route.abort()
      let body = Buffer.from(await response.arrayBuffer())
      if (old && response.headers.get('Content-Type')?.includes('json')) {
        const data = JSON.parse(body)
        const strip = value => { if (!value || typeof value !== 'object') return; for (const key of Object.keys(value)) { if (key.startsWith('card_cover_')) delete value[key]; else strip(value[key]) } }
        strip(data); body = Buffer.from(JSON.stringify(data))
      }
      await route.fulfill({ status: response.status, contentType: response.headers.get('Content-Type'), body })
    })
    await page.goto(`${origin}/__card-covers?view=${view}&id=${id}${reader ? '&reader=1' : ''}`)
    await page.locator(view === 'mall' ? '.prod-card' : '.option-panel').first().waitFor().catch(error => { console.error(test.errors, test.requests); throw error })
    return test
  }
  async function close(test) { assert.deepEqual(test.errors, []); await test.context.close() }
  function card(page, name) { return page.locator('.prod-card').filter({ has: page.locator('.prod-name', { hasText: name }) }) }
  function imageKey(src) {
    const url = new URL(src, origin)
    return [Number(url.pathname.match(/products\/(\d+)\/image/)?.[1]), url.searchParams.get('slot') || 'cover']
  }
  async function cardKey(card) { return imageKey(await card.locator('.prod-img img').getAttribute('src')) }
  async function detailKey(page) { return imageKey(await page.locator('.gallery-img img').getAttribute('src')) }
  async function chooseStyle(page, number) {
    await page.locator('.option-choice').filter({ hasText: `壁挂式书写板 款式${String(number).padStart(2, '0')}` }).locator('.option-choice-label').click()
    await assertEventually(async () => assert.equal((await detailKey(page))[0], 100 + number))
    await page.locator('.card-cover-actions').first().waitFor()
  }
  async function assertEventually(check) {
    let error
    for (let retry = 0; retry < 80; retry++) {
      try { await check(); return } catch (caught) { error = caught; await new Promise(resolve => setTimeout(resolve, 75)) }
    }
    throw error
  }
  async function assertNoOverflow(page) {
    const widths = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth])
    assert.ok(widths[0] <= widths[1], `horizontal overflow ${widths}`)
  }
  async function setCurrent(test, slot) {
    const page = test.page
    const actions = page.locator('.card-cover-actions').first()
    await actions.getByRole('button', { name: '设为卡片封面', exact: true }).click()
    await assertEventually(async () => assert.equal((await state()).covers[101], slot))
    await actions.getByText('卡片封面', { exact: true }).waitFor()
  }

  await reset()
  let test = await open()
  let board = card(test.page, '壁挂式书写板')
  const expected = [[103, 'cover'], [101, 'cover'], [102, 'detail-1'], [104, 'cover'], [105, 'cover'], [106, 'cover'], [109, 'other-1']]
  for (const key of [...expected, expected[0]]) {
    assert.deepEqual(await cardKey(board), key)
    await board.hover()
    await board.getByRole('button', { name: '下一张图片' }).click()
  }
  assert.equal(test.requests.some(path => /product-archive-products\/\d+\/detail/.test(path)), false)
  assert.equal(await card(test.page, '单图书写板').getByRole('button', { name: '下一张图片' }).count(), 0)
  assert.equal(await card(test.page, '无图书写板').locator('.prod-img-pl').count(), 1)
  assert.equal(await card(test.page, '无图书写板').getByRole('button', { name: '下一张图片' }).count(), 0)
  const ordinary = card(test.page, '讲台图片规则回归')
  for (const slot of ['cover', 'detail-1', 'other-1', 'other-2', 'cover']) {
    assert.deepEqual(await cardKey(ordinary), [301, slot])
    await ordinary.hover(); await ordinary.getByRole('button', { name: '下一张图片' }).click()
  }
  results.push('七个有效款式封面按代表款优先轮播；单图／缺图；普通商品仍最多四图；无完整图库请求')

  // Real shared embedded detail, real PUT view, ORM persistence and audit.
  await board.getByRole('button', { name: '加购', exact: true }).click()
  await test.page.locator('.option-panel').waitFor()
  await chooseStyle(test.page, 1)
  await test.page.locator('.detail-gallery').getByRole('button', { name: '下一张图片' }).click()
  assert.deepEqual(await detailKey(test.page), [101, 'detail-1'])
  let finishSave
  test.pause = new Promise(resolve => { finishSave = resolve })
  const actions = test.page.locator('.card-cover-actions').first()
  await actions.getByRole('button', { name: '设为卡片封面', exact: true }).click()
  await actions.getByRole('button', { name: '设为卡片封面', exact: true }).isDisabled().then(assert.ok)
  await test.page.locator('.drawer-close').click()
  assert.equal(await test.page.locator('.option-panel').count(), 1)
  assert.equal(test.writes.length, 1)
  finishSave(); test.pause = null
  await assertEventually(async () => assert.equal((await state()).covers[101], 'detail-1'))
  await actions.getByText('卡片封面', { exact: true }).waitFor()
  await test.page.locator('.drawer-close').click()
  await test.page.locator('.option-panel').waitFor({ state: 'hidden' })
  await board.hover(); await board.getByRole('button', { name: '下一张图片' }).click()
  assert.deepEqual(await cardKey(board), [101, 'detail-1'])
  await test.page.reload(); board = card(test.page, '壁挂式书写板'); await board.waitFor()
  await board.hover(); await board.getByRole('button', { name: '下一张图片' }).click()
  assert.deepEqual(await cardKey(board), [101, 'detail-1'])
  assert.equal((await state()).audits, 1)
  await close(test)
  results.push('嵌入详情保存→实时卡片更新→刷新保留→审计落库；保存中禁止重复／关闭')

  test = await open({ view: 'detail' })
  await chooseStyle(test.page, 1)
  await test.page.locator('.gallery-img').click()
  const gallery = test.page.locator('.mall-image-preview-dialog')
  await gallery.getByRole('button', { name: '下一张', exact: true }).click()
  await gallery.getByRole('button', { name: '下一张', exact: true }).click()
  const setButton = gallery.getByRole('button', { name: '设为卡片封面', exact: true })
  await setButton.focus(); await test.page.keyboard.press('Enter')
  await assertEventually(async () => assert.equal((await state()).covers[101], 'other-1'))
  await gallery.getByText('卡片封面', { exact: true }).waitFor()
  await test.page.keyboard.press('Escape')
  await chooseStyle(test.page, 4)
  assert.equal(await test.page.locator('.card-cover-actions').getByRole('button', { name: '恢复默认封面' }).count(), 0)
  await chooseStyle(test.page, 1)
  await test.page.locator('.card-cover-actions').first().getByRole('button', { name: '恢复默认封面' }).click()
  await assertEventually(async () => assert.equal((await state()).covers[101], null))
  assert.deepEqual(await detailKey(test.page), [101, 'cover'])
  await test.page.locator('.detail-gallery').getByRole('button', { name: '下一张图片' }).click()
  test.fail = true
  await test.page.locator('.card-cover-actions').first().getByRole('button', { name: '设为卡片封面', exact: true }).click()
  await test.page.getByText('隔离测试：保存失败', { exact: true }).waitFor()
  assert.equal((await state()).covers[101], null)
  assert.equal(await test.page.locator('.card-cover-actions').first().getByText('卡片封面', { exact: true }).count(), 0)
  test.fail = false
  await setCurrent(test, 'detail-1')
  await close(test)
  results.push('完整图库保留；放大图键盘设封面；切款独立；恢复默认；失败保留原值并可重试')

  test = await open({ view: 'detail', reader: true })
  assert.equal(await test.page.getByRole('button', { name: '设为卡片封面', exact: true }).count(), 0)
  const denied = await fetch(apiOrigin + '/api/maijie-mall/products/101/card-cover', { method: 'PUT', headers: { 'Content-Type': 'application/json', 'X-Test-Reader': '1' }, body: JSON.stringify({ slot: 'other-1' }) })
  assert.equal(denied.status, 403)
  await close(test)
  test = await open({ view: 'detail', old: true })
  await test.page.getByText('封面设置待发布后启用', { exact: true }).waitFor()
  assert.equal(await test.page.getByRole('button', { name: '设为卡片封面', exact: true }).isDisabled(), true)
  await close(test)
  test = await open({ view: 'detail', id: 301 })
  assert.equal(await test.page.locator('.card-cover-actions').count(), 0)
  await close(test)
  results.push('普通用户界面和服务端均禁止设置；旧生产接口只读兼容；其他类别无设置入口')

  test = await open({ view: 'detail', id: 201 })
  const singleActions = test.page.locator('.card-cover-actions').first()
  await singleActions.getByText('卡片封面', { exact: true }).waitFor()
  await singleActions.getByRole('button', { name: '设为卡片封面', exact: true }).click()
  await assertEventually(async () => assert.equal((await state()).covers[201], 'detail-1'))
  await singleActions.getByRole('button', { name: '恢复默认封面', exact: true }).click()
  await assertEventually(async () => assert.equal((await state()).covers[201], null))
  await singleActions.getByText('卡片封面', { exact: true }).waitFor()
  await close(test)
  results.push('单图自动封面也可显式设定，恢复默认后继续作为唯一封面')

  for (const [width, height] of [[1440, 960], [1920, 1080], [1024, 768], [390, 844]]) {
    test = await open({ width, height, view: 'detail' })
    await chooseStyle(test.page, 1)
    await test.page.locator('.detail-gallery').getByRole('button', { name: '下一张图片' }).click()
    if (width === 390) {
      await test.page.locator('.detail-gallery').getByRole('button', { name: '下一张图片' }).click()
      await setCurrent(test, 'other-1')
      await test.page.locator('.card-cover-actions').first().getByRole('button', { name: '恢复默认封面' }).click()
      await assertEventually(async () => assert.equal((await state()).covers[101], null))
      await test.page.locator('.detail-gallery').getByRole('button', { name: '上一张图片' }).click()
      await setCurrent(test, 'detail-1')
      results.push('390×844 实际设置封面、恢复默认和再次保存')
    }
    await test.page.locator('.card-cover-actions').first().scrollIntoViewIfNeeded()
    await assertNoOverflow(test.page)
    await test.page.screenshot({ path: join(output, `detail-${width}.png`), animations: 'disabled' })
    await test.page.locator('.gallery-img').click()
    await test.page.locator('.mall-image-preview-dialog').waitFor()
    await assertNoOverflow(test.page)
    const bounds = await test.page.locator('.mall-image-preview-dialog .card-cover-actions').boundingBox()
    assert.ok(bounds && bounds.y >= 0 && bounds.y + bounds.height <= height, JSON.stringify(bounds))
    await test.page.screenshot({ path: join(output, `gallery-${width}.png`), animations: 'disabled' })
    await close(test)
    test = await open({ width, height })
    await assertNoOverflow(test.page)
    await test.page.screenshot({ path: join(output, `cards-${width}.png`), animations: 'disabled' })
    await close(test)
    results.push(`${width}×${height} 详情、完整图库及卡片布局`)
  }
  await writeFile(join(output, 'results.json'), JSON.stringify({ passed: true, results, isolation: 'Disposable migrated SQLite; real Django view, permission checks, serializers, ORM and audit; mocked archive and identity; no production requests.' }, null, 2))
  console.log(JSON.stringify({ passed: true, results, output }, null, 2))
} catch (error) {
  if (browser) for (const context of browser.contexts()) for (const page of context.pages()) {
    await page.screenshot({ path: join(output, 'failure.png') }).catch(() => {})
    await writeFile(join(output, 'failure.html'), await page.content()).catch(() => {})
  }
  console.error(backendLog)
  throw error
} finally {
  await browser?.close()
  await server.close()
  if (useDocker) await new Promise(resolve => { const stop = spawn('docker', ['rm', '-f', containerName], { stdio: 'ignore' }); stop.once('exit', resolve) })
  backend.kill()
  await rm(temp, { recursive: true, force: true })
}
