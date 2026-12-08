import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__accessory-parameters.js'
const fixture = `
import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import ProductDetail from '/src/pages/ProductDetail.vue';
const router = createRouter({history:createMemoryHistory(),routes:[{path:'/',component:ProductDetail}]});
await router.push('/'); await router.isReady();
const app = createApp(ProductDetail,{productId:101,embedded:true,selectionMode:window.__mode || '',initialSnapshot:window.__snapshot});
app.use(createPinia()).use(router).use(ElementPlus).mount('#app');
window.__state = app._instance.setupState;
`
const option = (id, name) => ({ productId: id, shortName: name, quantity: 1 })
const supportOptions = [option(2001, '电动双屏支架'), option(2002, '手动单屏支架'), option(2003, '空参数支架')]
const accessoryOptions = [option(3001, '接口盒'), option(3002, '拍立传'), option(2001, '电动双屏支架'), option(4001, '网络异常配件')]
const groups = [
  { id: 1, name: '支架', required: true, selectionType: 'single', items: supportOptions },
  { id: 2, name: '配件', required: false, selectionType: 'multiple', items: accessoryOptions },
]
const accessories = {
  2001: { id: 201, name: '电动双屏支架', parameterRows: [
    { id: 1, scheme: '1. 承重：50kg\n2. 颜色：灰/蓝', tender: '承重：不少于50kg', bid: '承重：50kg' },
  ] },
  2002: { id: 202, name: '手动单屏支架', parameterRows: [{ id: 2, scheme: '承重：30kg', tender: '承重：不少于30kg', bid: '承重：30kg' }] },
  2003: { id: 203, name: '空参数支架', parameterRows: [] },
  3001: { id: 301, name: '接口盒', parameterRows: [{ id: 3, scheme: '接口：HDMI/USB', tender: '接口：含HDMI', bid: '接口：HDMI/USB' }] },
  3002: { id: 302, name: '拍立传', parameterRows: [{ id: 4, scheme: '传输：无线', tender: '传输：支持无线', bid: '传输：无线' }] },
  4001: { id: 401, name: '网络异常配件', parameterRows: [{ id: 5, scheme: '重试：成功', tender: '', bid: '' }] },
}
function parent(id) {
  return {
    id, product_archive_id: id + 900, name: id === 101 ? '尊享款讲台-001' : '另一款讲台',
    full_name: '讲台', brand: '迈杰', model: 'ELCP-GE', status: 'active', unit: '台', guide_price: 1000,
    category_path: ['自制设备', '讲台系列产品'],
  }
}
function parentArchive(id) {
  return {
    id, shortName: id === 1001 ? '尊享款讲台-001' : '另一款讲台', name: '讲台', brand: '迈杰', model: 'ELCP-GE',
    commodityFields: [],
    parameterRows: [
      { id: 'old', scheme: '旧参数：不应显示', tender: '', bid: '' },
      { id: 'new', sourceParameterId: 'old', scheme: '材质：钢制', tender: '材质：钢制招标要求', bid: '材质：钢制投标响应' },
    ],
    optionalGroups: id === 1001 ? groups : [{ id: 3, name: '配件', required: true, selectionType: 'single', items: [option(3002, '拍立传')] }],
  }
}
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-accessory-parameters-'))
const server = await createServer({ root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null }, plugins: [{
  name: 'accessory-parameters-fixture', resolveId: id => id === fixtureId ? id : null, load: id => id === fixtureId ? fixture : null,
  configureServer(vite) { vite.middlewares.use((req, res, next) => {
    if (req.url !== '/__accessory-parameters') return next()
    res.setHeader('Content-Type', 'text/html')
    res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
  }) },
}] })

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open(width = 1440, mode = '', snapshot = null) {
    const page = await browser.newPage({ viewport: { width, height: width < 768 ? 844 : 960 } })
    const errors = []
    const requests = []
    let releaseSlow
    let failOnce = true
    page.on('pageerror', error => errors.push(error.message))
    await page.addInitScript(({ mode, snapshot }) => {
      window.__mode = mode; window.__snapshot = snapshot
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async text => { window.__copied = text } } })
    }, { mode, snapshot })
    await page.route('**/api/maijie-mall/**', async route => {
      const url = new URL(route.request().url())
      const path = url.pathname
      let data = {}
      if (path.includes('/product-archive-products/')) {
        const id = Number(path.match(/product-archive-products\/(\d+)/)?.[1])
        requests.push(id)
        if (id === 2002 && requests.filter(value => value === id).length === 1) await new Promise(resolve => { releaseSlow = resolve })
        if (id === 4001 && failOnce) {
          failOnce = false
          await route.fulfill({ status: 503, contentType: 'application/json', body: JSON.stringify({ success: false, message: '测试读取失败' }) })
          return
        }
        data = id < 2000 ? parentArchive(id) : { ...accessories[id], id, optionalGroups: [] }
      } else if (path.endsWith('/products')) {
        const id = Number(url.searchParams.get('product_archive_id'))
        data = { items: [{ ...accessories[id], product_archive_id: id, status: 'active', guide_price: 100, unit: '件' }] }
      } else if (path.match(/\/products\/\d+$/)) {
        data = parent(Number(path.split('/').at(-1)))
      }
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true, data, message: '' }) })
    })
    await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__accessory-parameters`)
    try {
      await page.getByRole('region', { name: '配件参数 · 电动双屏支架', exact: true }).getByText('50kg').first().waitFor()
    } catch (error) {
      console.log('配件参数诊断', JSON.stringify({ errors, requests, state: await page.evaluate(() => ({
        ready: window.__state?.optionsReady, selections: window.__state?.selectedOptions,
        groups: window.__state?.optionGroups, blocks: window.__state?.parameterBlocks,
        text: document.body.innerText,
      })) }))
      throw error
    }
    return { page, errors, requests, release: () => releaseSlow?.() }
  }
  function group(page, label) { return page.locator('.option-group').filter({ has: page.getByRole('heading', { name: label, exact: true }) }) }
  function block(page, name) { return page.getByRole('region', { name: `配件参数 · ${name}`, exact: true }) }
  async function copy(page, column = '方案参数') {
    await page.getByRole('button', { name: `复制${column}`, exact: true }).click()
    return page.evaluate(() => window.__copied)
  }

  for (const width of [1440, 1024, 390]) {
    const { page, errors, requests, release } = await open(width)
    assert.deepEqual(requests.filter(id => id >= 2000), [2001])
    assert.equal(await page.getByText('旧参数：不应显示', { exact: true }).count(), 0)
    assert.equal(await copy(page), '产品参数 · 尊享款讲台-001\n1. 材质：钢制\n\n配件参数 · 电动双屏支架\n1. 承重：50kg\n2. 颜色：灰/蓝')
    assert.ok((await copy(page, '招标参数')).includes('配件参数 · 电动双屏支架\n1. 承重：不少于50kg'))
    assert.ok((await copy(page, '投标参数')).includes('配件参数 · 电动双屏支架\n1. 承重：50kg'))

    await group(page, '配件').getByRole('button', { name: '接口盒' }).click()
    await block(page, '接口盒').getByText(/接口：\s*HDMI\/USB/).first().waitFor()
    await group(page, '配件').getByRole('button', { name: '拍立传' }).click()
    await block(page, '拍立传').getByText(/传输：\s*无线/).first().waitFor()
    const all = await copy(page)
    assert.ok(all.includes('配件参数 · 接口盒\n1. 接口：HDMI/USB'))
    assert.ok(all.includes('配件参数 · 拍立传\n1. 传输：无线'))
    await group(page, '配件').getByRole('button', { name: '电动双屏支架' }).click()
    assert.equal(await block(page, '电动双屏支架').count(), 1)
    assert.equal((await copy(page)).match(/配件参数 · 电动双屏支架/g).length, 1)
    await group(page, '配件').getByRole('button', { name: '电动双屏支架' }).click()
    await group(page, '配件').getByRole('button', { name: '接口盒' }).click()
    assert.equal(await block(page, '接口盒').count(), 0)
    assert.equal((await copy(page)).includes('HDMI/USB'), false)

    await group(page, '支架').getByRole('button', { name: '手动单屏支架' }).click()
    await block(page, '手动单屏支架').getByText('正在读取配件参数…', { exact: true }).waitFor()
    assert.equal(await page.getByRole('button', { name: '复制方案参数', exact: true }).isDisabled(), true)
    await group(page, '支架').getByRole('button', { name: '电动双屏支架' }).click()
    release()
    await page.waitForFunction(() => !window.__state.accessoryParameterDetails['2002']?.loading)
    assert.equal(await block(page, '手动单屏支架').count(), 0)
    assert.equal((await copy(page)).includes('30kg'), false)
    await group(page, '支架').getByRole('button', { name: '手动单屏支架' }).click()
    await block(page, '手动单屏支架').getByText(/承重：\s*30kg/).first().waitFor()
    assert.equal(requests.filter(id => id === 2002).length, 1)
    assert.equal((await copy(page)).includes('50kg'), false)

    await group(page, '配件').getByRole('button', { name: '网络异常配件' }).click()
    await block(page, '网络异常配件').getByRole('alert').waitFor()
    assert.ok((await block(page, '网络异常配件').getByRole('alert').innerText()).includes('配件参数读取失败，请重试'))
    assert.equal(await page.getByRole('button', { name: '复制方案参数', exact: true }).isDisabled(), true)
    await page.getByRole('button', { name: '重新加载网络异常配件的参数', exact: true }).click()
    await block(page, '网络异常配件').getByText(/重试：\s*成功/).waitFor()
    assert.ok((await copy(page)).includes('配件参数 · 网络异常配件\n1. 重试：成功'))

    await group(page, '支架').getByRole('button', { name: '空参数支架' }).click()
    await block(page, '空参数支架').getByText('产品档案暂未填写该配件的参数', { exact: true }).waitFor()
    if (width === 1440) {
      await group(page, '支架').getByRole('button', { name: '电动双屏支架' }).click()
      await mkdir('/tmp/mall-accessory-parameters', { recursive: true })
      await page.getByRole('heading', { name: '产品参数', exact: true }).scrollIntoViewIfNeeded()
      await page.screenshot({ path: '/tmp/mall-accessory-parameters/desktop.png', animations: 'disabled' })
    }
    // Exercise the existing product-variant reload path: old selections and
    // cached accessory rows must disappear when the displayed product changes.
    await page.evaluate(() => window.__state.loadProduct(102))
    await block(page, '拍立传').getByText(/传输：\s*无线/).first().waitFor()
    assert.equal(await block(page, '电动双屏支架').count(), 0)
    assert.equal(await block(page, '网络异常配件').count(), 0)
    assert.ok((await copy(page)).startsWith('产品参数 · 另一款讲台'))
    assert.deepEqual(errors, [])
    await page.close()
    console.log(`配件参数 ${width}px 交互与复制通过。`)
  }
  const restored = await open(1280, 'solution', { option_selection: [{ key: 'archive-optional-group-2', selected: ['archive-optional-group-2-product-3002-1'] }] })
  await block(restored.page, '拍立传').getByText(/传输：\s*无线/).first().waitFor()
  assert.ok((await copy(restored.page)).includes('配件参数 · 拍立传'))
  assert.deepEqual(restored.errors, [])
  await restored.page.close()
  console.log('配件参数：1440/1024/390 展示、三种参数复制、单/多选和取消、去重、按需加载及缓存、加载保护、失败重试、切换产品及方案选配恢复通过。')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
