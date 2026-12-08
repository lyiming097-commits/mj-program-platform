import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-recommended-lectern-size-'))
const output = process.env.MALL_TEST_OUTPUT || '/tmp/mall-recommended-lectern-size'
await mkdir(output, { recursive: true })
const fixtureId = '/__recommended-lectern-size.js'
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
const app = createApp(ProductDetail, { productId: 101, embedded: true })
for (const [name, icon] of Object.entries(icons)) app.component(name, icon)
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
window.__state = app._instance.setupState
`

const lengthKey = 'commodity-field-1787649325127-9le4neh'
const length1400Key = 'commodity-option-1793347192937-t2cr1m7'
const length1600Key = 'commodity-option-1793347207203-lfbkobf'
const commodityBase = {
  id: 68,
  name: '乐享款讲台-007',
  shortName: '乐享款讲台-007',
  representativeProductId: 304,
}

function commodityMembers(categoryName, count = 2) {
  return [
    {
      id: 101,
      product_archive_id: 304,
      name: '乐享款讲台-007（1.6米）',
      category_name: categoryName,
      category_path: ['自制设备', '智能讲台系列产品', categoryName],
      commodity_values: { [lengthKey]: length1600Key },
      commodity: { ...commodityBase, isRepresentative: true, commodityValues: { [lengthKey]: length1600Key } },
    },
    {
      id: 102,
      product_archive_id: 1161,
      name: '乐享款讲台-007（1.4米）',
      category_name: categoryName,
      category_path: ['自制设备', '智能讲台系列产品', categoryName],
      commodity_values: { [lengthKey]: length1400Key },
      commodity: { ...commodityBase, isRepresentative: false, commodityValues: { [lengthKey]: length1400Key } },
    },
  ].slice(0, count)
}

function mallProduct(id, categoryName, count = 2) {
  const member = commodityMembers(categoryName, count).find(item => item.id === id)
  return {
    ...member,
    full_name: member.name,
    status: 'active',
    unit: '台',
    guide_price: id === 101 ? 7920 : 7600,
    commodity_products: commodityMembers(categoryName, count),
  }
}

function archiveProduct(id, categoryName) {
  const isRepresentative = id === 304
  return {
    id,
    name: isRepresentative ? '乐享款讲台-007（1.6米）' : '乐享款讲台-007（1.4米）',
    shortName: isRepresentative ? '乐享款讲台-007（1.6米）' : '乐享款讲台-007（1.4米）',
    productDomain: '自制设备',
    levelTwo: '智能讲台系列产品',
    category: categoryName,
    commodity: { ...commodityBase },
    commodityFields: [{
      key: lengthKey,
      name: '长度',
      label: '长度',
      enabled: true,
      required: true,
      valueOptionKey: isRepresentative ? length1600Key : length1400Key,
      options: [
        { key: length1400Key, label: '1400mm', enabled: true },
        { key: length1600Key, label: '1600mm', enabled: true },
      ],
    }],
    optionalGroups: [],
    parameterRows: [],
  }
}

const server = await createServer({
  root,
  cacheDir,
  base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'recommended-lectern-size-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((request, response, next) => {
        if (request.url !== '/__recommended-lectern-size') return next()
        response.setHeader('Content-Type', 'text/html')
        response.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`

  async function open(width, categoryName = '讲台系列产品', memberCount = 2) {
    const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 960 } })
    const errors = []
    const requests = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => { if (message.type() === 'error') errors.push(message.text()) })
    await page.route('**/api/**', route => {
      const path = new URL(route.request().url()).pathname
      if (!path.startsWith('/api/')) return route.continue()
      requests.push(path)
      const mallProductId = Number(path.match(/\/products\/(101|102)$/)?.[1])
      const archiveProductId = Number(path.match(/product-archive-products\/(304|1161)\/detail$/)?.[1])
      const data = mallProductId ? mallProduct(mallProductId, categoryName, memberCount)
        : archiveProductId ? archiveProduct(archiveProductId, categoryName)
          : { items: [], total: 0 }
      return route.fulfill({ json: { success: true, data } })
    })
    await page.goto(`${origin}/__recommended-lectern-size`)
    await page.waitForFunction(() => window.__state?.optionsReady).catch(async error => {
      console.error(JSON.stringify({ categoryName, requests, errors, body: await page.locator('body').innerText() }))
      throw error
    })
    return { page, errors }
  }

  const lengthGroup = page => page.locator('.option-group').filter({
    has: page.getByRole('heading', { name: '长度', exact: true }),
  })

  for (const width of [1440, 1024]) {
    const { page, errors } = await open(width)
    const group = lengthGroup(page)
    await group.getByRole('button', { name: '1600mm（推荐尺寸）', exact: true }).waitFor()
    assert.equal(await group.locator('.recommended-size-note:visible').count(), 1)
    assert.equal(await group.getByRole('button', { name: '1400mm', exact: true }).count(), 1)

    await group.getByRole('button', { name: '1400mm', exact: true }).click()
    await page.waitForFunction(() => Number(window.__state?.product?.id) === 102)
    await lengthGroup(page).getByRole('button', { name: '1600mm（推荐尺寸）', exact: true }).waitFor()
    assert.equal(await lengthGroup(page).getByRole('button', { name: '1400mm', exact: true }).getAttribute('aria-pressed'), 'true')
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
    assert.deepEqual(errors, [])
    await page.screenshot({ path: join(output, `recommended-size-${width}.png`), animations: 'disabled' })
    await page.close()
  }

  const mobile = await open(390)
  assert.equal(await lengthGroup(mobile.page).locator('.recommended-size-note:visible').count(), 0)
  assert.deepEqual(mobile.errors, [])
  await mobile.page.close()

  const otherCategory = await open(1440, '办公家具系列产品')
  assert.equal(await lengthGroup(otherCategory.page).locator('.recommended-size-note:visible').count(), 0)
  assert.deepEqual(otherCategory.errors, [])
  await otherCategory.page.close()

  const singleProduct = await open(1440, '讲台系列产品', 1)
  assert.equal(await lengthGroup(singleProduct.page).locator('.recommended-size-note:visible').count(), 0)
  assert.equal(await lengthGroup(singleProduct.page).getByRole('button', { name: '1600mm', exact: true }).count(), 1)
  assert.deepEqual(singleProduct.errors, [])
  await singleProduct.page.close()

  console.log(`讲台代表产品推荐尺寸检查通过，截图目录：${output}`)
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
