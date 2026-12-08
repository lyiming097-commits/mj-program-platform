import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-sidebar-category-filter-'))
const evidenceDir = process.env.SCREENSHOT_DIR || cacheDir
await mkdir(evidenceDir, { recursive: true })
const fixtureId = '/__mall-sidebar-category-filter.js'
const fixture = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import MallHome from '/src/pages/MallHome.vue'
const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/mall', component: MallHome }] })
await router.push('/mall' + window.location.search); await router.isReady()
const app = createApp(MallHome)
for (const [name, icon] of Object.entries(icons)) app.component(name, icon)
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
`

const filteredTopNames = ['自制设备', '自制家具', '合作设备', '合作家具']
const secondName = name => name === '自制设备' ? '智能讲台系列产品' : `${name}有货二级`
const thirdName = name => name === '自制设备' ? '演讲台系列产品' : `${name}有货三级`
const categories = filteredTopNames.map((name, index) => {
  const baseId = index * 10 + 1
  return {
    id: baseId,
    name,
    product_count: 3,
    children: [
      { id: baseId + 1, name: secondName(name), product_count: 3, children: [
        { id: baseId + 2, name: thirdName(name), product_count: 3, children: [
          { id: baseId + 5, name: '子分类', product_count: 2, children: [] },
          { id: baseId + 6, name: '默认分类', product_count: 1, children: [] },
          { id: baseId + 9, name: '空子类', product_count: 0, children: [] },
        ] },
        { id: baseId + 7, name: index === 0 ? '讲台显示器系列产品' : '未细分系列', product_count: 4,
          children: [{ id: baseId + 8, name: '默认分类', product_count: 0, children: [] }] },
        { id: baseId + 3, name: `${name}空三级`, product_count: 0, children: [] },
      ] },
      { id: baseId + 4, name: `${name}空二级`, product_count: 0, children: [] },
    ],
  }
})
categories.push({
  id: 100,
  name: '其他分类',
  product_count: 0,
  children: [{ id: 101, name: '其他分类空二级', product_count: 0, children: [] }],
})

categories.push({id: 102, name: '默认分类', product_count: 1, children: []})

const server = await createServer({
  root,
  cacheDir,
  base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'mall-sidebar-category-filter-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((request, response, next) => {
        if (request.url.split('?')[0] !== '/__mall-sidebar-category-filter') return next()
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
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__mall-sidebar-category-filter`

  for (const width of [1440, 1024]) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/api/maijie-mall/**', route => {
      const requestUrl = new URL(route.request().url())
      const path = requestUrl.pathname
      const categoryId = Number(requestUrl.searchParams.get('category_id'))
      const leafProducts = [1, 2].map(index => ({
        id: 1000 + index, name: `演讲台样例 ${index}`, category_path: ['自制设备', secondName('自制设备'), thirdName('自制设备'), '子分类'],
        guide_price: 100, display_price: 100,
      }))
      const data = path.endsWith('/categories') ? categories
        : path.endsWith('/mall-price-preference') ? { price_type: 'market_reference', price_label: '媒体价格' }
          : path.endsWith('/cart-items') ? { total_count: 0 }
            : path.endsWith('/products') && categoryId === 8 ? { items: Array.from({length:4}, (_, i) => ({id: 2000 + i, name: '显示器样例 ' + (i + 1), category_path: ['自制设备', '智能讲台系列产品', '讲台显示器系列产品']})), total: 4 }
            : path.endsWith('/products') && categoryId === 6 ? { items: leafProducts, total: leafProducts.length }
              : { items: [], total: 0 }
      return route.fulfill({ json: { success: true, data } })
    })
    await page.goto(url)

    const topCategoryBar = page.locator('.homepage-primary-categories')
    await topCategoryBar.getByRole('button', { name: '自制设备', exact: true }).waitFor()
    for (const topName of filteredTopNames) {
      assert.equal(await topCategoryBar.getByRole('button', { name: topName, exact: true }).count(), 1)
      await topCategoryBar.getByRole('button', { name: topName, exact: true }).click()
      const sidebar = page.getByRole('complementary', { name: '商品分类筛选' })
      await sidebar.getByText(secondName(topName), { exact: true }).waitFor()
      assert.equal(await sidebar.getByText(`${topName}空二级`, { exact: true }).count(), 0)
      await sidebar.getByRole('button').filter({ hasText: secondName(topName) }).click()
      await sidebar.getByText(thirdName(topName), { exact: true }).waitFor()
      assert.equal(await sidebar.getByText(`${topName}空三级`, { exact: true }).count(), 0)
      await sidebar.getByRole('button').filter({ hasText: thirdName(topName) }).click()
      const fourth = sidebar.getByRole('group', { name: `${thirdName(topName)}的子分类` })
      await fourth.getByRole('button', { name: /子分类/ }).waitFor()
      assert.equal(await fourth.getByText('默认分类', { exact: true }).count(), 0)
      assert.equal(await fourth.getByText('空子类', { exact: true }).count(), 0)
      assert.equal(await page.getByText('四级分类', { exact: true }).count(), 0)
      const leafId = categories.find(item => item.name === topName).children[0].children[0].children[0].id
      await Promise.all([
        page.waitForRequest(req => new URL(req.url()).pathname.endsWith('/products') && new URL(req.url()).searchParams.get('category_id') === String(leafId)),
        fourth.getByRole('button', { name: /子分类/ }).click(),
      ])
      await page.getByRole('heading', { name: '子分类', exact: true }).waitFor()
      if (topName === '自制设备') {
        await page.getByText('演讲台样例 1', { exact: true }).first().waitFor()
        await page.screenshot({ path: join(evidenceDir, `fourth-filter-${width}.png`) })
      }
      await sidebar.getByRole('button').filter({ hasText: thirdName(topName) }).first().click()
      await page.getByRole('heading', { name: thirdName(topName), exact: true }).waitFor()
      if (topName === '自制设备') {
        const series = sidebar.getByRole('button', { name: /讲台显示器系列产品/ })
        await series.click()
        await page.getByRole('heading', {name:'讲台显示器系列产品', exact:true}).waitFor()
        await page.getByText('显示器样例 4', {exact:true}).first().waitFor()
        assert.equal(await series.getAttribute('aria-expanded'), null)
        assert.equal(await sidebar.locator('.fourth-category-options').count(), 0)
        assert.equal(await sidebar.getByText(/默认分类|暂无细分|四级分类/).count(), 0)
        await page.screenshot({ path: join(evidenceDir, `display-series-${width}.png`) })
      }

    }

    assert.equal(await topCategoryBar.getByRole('button', { name: '其他分类', exact: true }).count(), 0)
    assert.equal(await topCategoryBar.getByRole('button', { name: '默认分类', exact: true }).count(), 0)
    await Promise.all([
      page.waitForRequest(req => new URL(req.url()).pathname.endsWith('/products') && new URL(req.url()).searchParams.get('category_id') === '8'),
      page.goto(url + '?category_id=9'),
    ])
    await page.getByRole('heading', {name:'讲台显示器系列产品', exact:true}).waitFor()
    assert.equal(await page.locator('.fourth-category-options').count(), 0)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true)
    assert.deepEqual(errors, [])
    await page.screenshot({ path: join(cacheDir, `sidebar-filter-${width}.png`), fullPage: true })
    await page.close()
  }

  console.log(`商城左侧分类过滤检查通过，截图目录：${evidenceDir}`)
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
