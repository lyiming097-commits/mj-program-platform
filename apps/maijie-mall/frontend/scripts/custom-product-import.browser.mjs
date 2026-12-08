import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__custom-product-import-regression.js'
const fixture = `
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import { RouterView, createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import DiscountProductManage from '/src/pages/DiscountProductManage.vue'

const routes = [
  { path: '/admin/custom-products', component: DiscountProductManage },
  { path: '/admin/discount-products', component: DiscountProductManage },
  { path: '/admin/custom-products/edit/:id?', component: { render: () => h('p', '定制商品编辑') } },
  { path: '/admin/discount-products/edit/:id?', component: { render: () => h('p', '折扣商品编辑') } },
]
const router = createRouter({ history: createMemoryHistory(), routes })
await router.push('/admin/custom-products')
await router.isReady()
createApp({ render: () => h(RouterView) }).use(createPinia()).use(router).use(ElementPlus).mount('#app')
`

const server = await createServer({
  root,
  base: '/',
  server: { host: '127.0.0.1', port: 0 },
  plugins: [{
    name: 'custom-product-import-regression-fixture',
    resolveId(id) { if (id === fixtureId) return id },
    load(id) { if (id === fixtureId) return fixture },
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__custom-product-import-regression') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})

const sourceProducts = [
  {
    id: 101,
    product_archive_id: 91001,
    name: '可定制讲台',
    full_name: '智能可定制讲台',
    brand: '迈杰',
    model: 'MJ-CUSTOM-01',
    kingdee_code: 'ARCHIVE-91001',
    category_id: 12,
    category_path: ['自制设备', '讲台设备'],
    guide_price: 2800,
    status: 'active',
    image_url: '',
    already_imported: false,
    imported_product_id: null,
  },
  {
    id: 102,
    product_archive_id: 91002,
    name: '定制控制终端',
    full_name: '定制控制终端',
    brand: '迈杰',
    model: 'MJ-CUSTOM-02',
    kingdee_code: 'ARCHIVE-91002',
    category_id: 22,
    category_path: ['人工智能教室产品', '控制设备'],
    guide_price: 3600,
    status: 'inactive',
    image_url: '',
    already_imported: true,
    imported_product_id: 502,
  },
]
const importedProducts = []
const importRequests = []
const sourceOptionRequests = []

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const browserErrors = []
  page.on('pageerror', error => browserErrors.push(error.message))
  await page.route('**/api/maijie-mall/**', async route => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    const envelope = data => ({ success: true, data, message: '操作成功' })

    if (path.endsWith('/categories')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify(envelope([
        { id: 10, name: '自制设备', children: [{ id: 11, name: '教学设备', children: [{ id: 12, name: '讲台设备', children: [] }] }] },
        { id: 20, name: '人工智能教室产品', children: [{ id: 21, name: '控制设备', children: [{ id: 22, name: '控制终端', children: [] }] }] },
      ])) })
      return
    }
    if (path.endsWith('/custom-products/source-options')) {
      const keyword = String(url.searchParams.get('keyword') || '').trim()
      const categoryId = Number(url.searchParams.get('category_id') || 0)
      sourceOptionRequests.push({ keyword, categoryId })
      const categoryDescendants = {
        10: [10, 11, 12],
        11: [11, 12],
        20: [20, 21, 22],
        21: [21, 22],
      }
      const rows = sourceProducts.filter(item => (
        (!keyword || [item.name, item.full_name, item.brand, item.model, item.kingdee_code].join(' ').includes(keyword))
        && (!categoryId || (categoryDescendants[categoryId] || [categoryId]).includes(item.category_id))
      ))
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify(envelope({ items: rows, total: rows.length, page: 1, page_size: 20 })) })
      return
    }
    if (path.endsWith('/custom-products') && request.method() === 'POST') {
      const payload = request.postDataJSON()
      importRequests.push(payload)
      const source = sourceProducts.find(item => item.product_archive_id === Number(payload.product_archive_id))
      source.already_imported = true
      source.imported_product_id = 501
      const imported = { ...source, id: 501, product_archive_id: null, is_custom_product: true, updated_at: '2026-09-24T15:00:00' }
      importedProducts.splice(0, importedProducts.length, imported)
      await route.fulfill({ status: 201, contentType: 'application/json', body: JSON.stringify({ success: true, data: imported, message: '已加入定制商品' }) })
      return
    }
    if (path.endsWith('/custom-products')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify(envelope({ items: importedProducts, total: importedProducts.length, page: 1, page_size: 20 })) })
      return
    }
    if (path.endsWith('/discount-products')) {
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify(envelope({ items: [], total: 0, page: 1, page_size: 20 })) })
      return
    }
    await route.fulfill({ status: 404, contentType: 'application/json', body: JSON.stringify({ success: false, message: '未模拟的接口' }) })
  })

  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__custom-product-import-regression`)
  const openButton = page.getByRole('button', { name: '从产品档案录入', exact: true })
  await openButton.waitFor({ state: 'visible' })
  await openButton.click()

  const drawer = page.getByRole('dialog', { name: '从产品档案录入', exact: true })
  await drawer.waitFor({ state: 'visible' })
  await drawer.getByText('可定制讲台', { exact: true }).waitFor()
  assert.match(await drawer.locator('.source-catalog-picker .el-select').first().innerText(), /自制设备/, '一级分类应默认显示自制设备')
  assert.equal(sourceOptionRequests.at(-1)?.categoryId, 10, '首次产品查询应按自制设备分类过滤')
  assert.equal(await drawer.getByText('定制控制终端', { exact: true }).count(), 0, '默认只展示自制设备分类下的产品')
  await page.waitForTimeout(400)
  const drawerBox = await drawer.boundingBox()
  assert.equal(Boolean(drawerBox && drawerBox.x > 200 && drawerBox.width > 900), true, '桌面端应从右侧展开宽抽屉')
  assert.equal(Math.abs((drawerBox?.x || 0) + (drawerBox?.width || 0) - 1440) <= 2, true, '桌面抽屉右侧应贴合视口')
  await page.screenshot({ path: '/tmp/maijie-mall-custom-product-import-desktop.png', fullPage: true })

  await page.mouse.click(100, 420)
  await drawer.waitFor({ state: 'hidden' })
  await openButton.click()
  await drawer.waitFor({ state: 'visible' })
  await drawer.getByText('可定制讲台', { exact: true }).waitFor()

  await drawer.getByTestId('custom-product.archive-import.search').fill('讲台')
  await page.waitForTimeout(500)
  assert.equal(await drawer.getByText('定制控制终端', { exact: true }).count(), 0)
  await drawer.getByRole('button', { name: '选择可定制讲台', exact: true }).first().click()
  await drawer.getByRole('button', { name: '确认录入 1 项定制商品', exact: true }).click()
  await drawer.getByRole('status').filter({ hasText: '已成功录入 1 项定制商品' }).waitFor()
  assert.deepEqual(importRequests, [{ product_archive_id: 91001 }])
  assert.equal(await drawer.getByText('已录入', { exact: true }).count() >= 1, true)

  await drawer.getByRole('button', { name: /关闭|Close/i }).click()
  await drawer.waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: '折扣商品管理', exact: true }).click()
  await page.getByRole('heading', { name: '折扣商品管理', exact: true }).waitFor()
  assert.equal(await page.getByRole('button', { name: '从产品档案录入', exact: true }).count(), 0)

  await page.getByRole('button', { name: '定制商品管理', exact: true }).click()
  await openButton.waitFor({ state: 'visible' })
  await page.setViewportSize({ width: 390, height: 844 })
  await openButton.click()
  await drawer.waitFor({ state: 'visible' })
  await page.waitForTimeout(400)
  const viewportHasOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)
  assert.equal(viewportHasOverflow, false, '手机宽度下页面不应出现整体横向滚动')
  const mobileDrawerBox = await drawer.boundingBox()
  assert.equal(Math.round(mobileDrawerBox?.width || 0), 390, '手机端抽屉应占满屏宽')
  assert.equal(Math.round(mobileDrawerBox?.x || 0), 0, '手机端抽屉左侧应贴合视口')
  await page.screenshot({ path: '/tmp/maijie-mall-custom-product-import-mobile.png', fullPage: true })
  assert.deepEqual(browserErrors, [])
  console.log('定制商品产品档案录入抽屉：默认分类、遮罩关闭、搜索、选择录入、去重状态及移动端布局通过')
} finally {
  await browser?.close()
  await server.close()
}
