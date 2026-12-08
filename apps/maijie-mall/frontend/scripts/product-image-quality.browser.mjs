import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-image-quality-'))
const fixtureId = '/__image-quality.js'
const fixture = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import ProductDetail from '/src/pages/ProductDetail.vue'
const router = createRouter({history:createMemoryHistory(),routes:[{path:'/',component:ProductDetail}]})
await router.push('/'); await router.isReady()
const app = createApp(ProductDetail,{productId:101,embedded:true,viewOnly:true})
for (const [name, icon] of Object.entries(icons)) app.component(name, icon)
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
`
const server = await createServer({
  root, cacheDir, base:'/', server:{host:'127.0.0.1',port:0,hmr:false,watch:null},
  plugins:[{
    name:'image-quality-fixture', resolveId:id => id === fixtureId ? id : null,
    load:id => id === fixtureId ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req, res, next) => {
      if (req.url !== '/__image-quality') return next()
      res.setHeader('Content-Type', 'text/html')
      res.end('<div id="app" style="padding:16px"></div><script type="module" src="' + fixtureId + '"></script>')
    }) },
  }],
})
const imageUrl = (slot, thumbnail = false) => '/api/maijie-mall/product-archive-products/1001/image?slot=' + slot
  + (thumbnail ? '&variant=thumbnail' : '&variant=preview') + '&revision=image-test&image_quality=detail-v2'
let browser, page
try {
  await server.listen()
  browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined})
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  const renderer = await browser.newPage()
  const imageData = await renderer.evaluate(() => [640, 1600, 3200].map(width => {
    const canvas = document.createElement('canvas')
    canvas.width = width; canvas.height = width * 3 / 4
    const context = canvas.getContext('2d')
    // Model white-backed small images and an original with transparency.
    if (width !== 3200) {
      context.fillStyle = '#fff'; context.fillRect(0, 0, canvas.width, canvas.height)
    }
    context.strokeStyle = '#2563eb'; context.lineWidth = 1
    for (let x = 0; x < width; x += width / 64) {
      context.beginPath(); context.moveTo(x, 0); context.lineTo(x, canvas.height); context.stroke()
    }
    context.fillStyle = '#0f172a'; context.font = `${width / 24}px sans-serif`
    context.fillText(`${width}px image regression`, width / 12, canvas.height / 2)
    return canvas.toDataURL('image/png').split(',')[1]
  }))
  await renderer.close()
  const [thumbnail, detail, preview] = imageData.map(data => Buffer.from(data, 'base64'))

  async function open({width = 1440, mode = 'archive'} = {}) {
    page = await browser.newPage({viewport:{width,height:width < 768 ? 844 : 960}})
    const errors = [], imageRequests = [], pending = []
    const gate = { open: false }
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const url = new URL(route.request().url()), path = url.pathname
      if (!path.startsWith('/api/')) return route.continue()
      if (path.endsWith('/image')) {
        const variant = url.searchParams.get('variant')
        const small = url.searchParams.has('width') || variant === 'thumbnail'
        const full = variant === 'original' || url.searchParams.get('original') === '1'
        imageRequests.push({slot:url.searchParams.get('slot'),small,full,variant})
        if (mode === 'broken-all' || (!small && mode === 'broken-preview') || (full && mode === 'broken-original')) {
          return route.fulfill({status:404,body:''})
        }
        if (!small && mode === 'slow' && !gate.open) await new Promise(resolve => pending.push({resolve,slot:url.searchParams.get('slot'),variant}))
        // Aborted old requests may complete after navigation; they must never
        // replace the currently selected picture or keep the test running.
        return route.fulfill({contentType:'image/png',body:small ? thumbnail : variant === 'detail' ? detail : preview}).catch(() => {})
      }
      let data = []
      if (path.endsWith('/products/101')) data = {
        id:101, product_archive_id:mode === 'local' ? null : 1001,
        name:'图片清晰度回归产品', status:'active', unit:'台', guide_price:1000,
        media:[{type:'image',url:imageUrl('cover',true),preview_url:mode === 'missing-preview' ? '' : imageUrl('cover')}],
      }
      else if (path.includes('/product-archive-products/') && path.endsWith('/detail')) data = {
        id:1001, shortName:'图片清晰度回归产品', imageThumb:imageUrl('cover',true),
        imagePreview:mode === 'missing-preview' ? '' : imageUrl('cover'),
        detailImageThumbs:[imageUrl('detail-1',true)],
        detailImagePreviews:[mode === 'missing-preview' ? '' : imageUrl('detail-1')],
      }
      await route.fulfill({json:{success:true,data}})
    })
    await page.goto(origin + '/__image-quality')
    return {errors,imageRequests,pending,gate}
  }
  const main = () => page.locator('.gallery-main > .gallery-img').locator('.el-image__inner').first()
  async function checkMain(width, slot = 'cover') {
    await main().waitFor()
    await page.waitForFunction(({width,slot}) => {
      const img = document.querySelector('.gallery-main .el-image__inner')
      return img?.complete && img.naturalWidth === width && new URL(img.currentSrc).searchParams.get('slot') === slot
    }, {width,slot})
    assert.equal(await main().evaluate(img => img.naturalWidth), width)
  }
  async function assertTransparent(locator) {
    assert.equal(await locator.evaluate(img => {
      const canvas = document.createElement('canvas')
      canvas.width = 16; canvas.height = 16
      const context = canvas.getContext('2d')
      context.drawImage(img, 0, 0)
      return context.getImageData(5, 5, 1, 1).data[3]
    }), 0, '原图应保留透明像素')
  }
  async function watchViewerSources() {
    await page.evaluate(() => {
      window.viewerSources = []
      window.viewerSourceObserver?.disconnect()
      window.viewerSourceObserver = new MutationObserver(records => {
        for (const record of records) {
          if (record.target.matches('.mall-image-preview-main') && record.attributeName === 'src') {
            window.viewerSources.push(record.target.getAttribute('src'))
          }
        }
      })
      window.viewerSourceObserver.observe(document.body, {subtree:true,attributes:true,attributeFilter:['src']})
    })
  }

  for (const width of [1440, 1024, 390]) {
    const {errors,imageRequests} = await open({width})
    await checkMain(1600)
    assert.equal(await main().evaluate(img => new URL(img.currentSrc).searchParams.has('width')), false)
    const thumbs = page.locator('.gallery-thumbs .el-image__inner')
    await page.waitForFunction(() => [...document.querySelectorAll('.gallery-thumbs .el-image__inner')]
      .every(img => img.complete && img.naturalWidth === 640))
    assert.equal(await thumbs.count(), 2)
    assert.ok(imageRequests.filter(request => !request.small).every(request => request.variant === 'detail' && request.slot === 'cover'),
      '普通详情只升级当前主图，缩略栏继续使用小图')
    if (width === 1440) await page.screenshot({path:join(cacheDir,'detail-clear-image.png'),animations:'disabled'})
    await page.getByRole('button',{name:'下一张图片',exact:true}).click({force:true})
    await checkMain(1600, 'detail-1')
    assert.ok(imageRequests.every(request => !request.full), '没有打开弹窗就不请求原图')
    await main().click()
    const dialog = page.getByRole('dialog')
    await dialog.waitFor()
    await page.waitForFunction(() => document.querySelector('.mall-image-preview-main')?.naturalWidth === 3200)
    assert.equal(await dialog.locator('.mall-image-preview-main').evaluate(img => new URL(img.currentSrc).searchParams.get('variant')), 'original')
    assert.equal(await dialog.locator('.mall-image-preview-main').evaluate(img => new URL(img.currentSrc).searchParams.get('image_quality')), 'original-v1')
    assert.equal(await dialog.locator('.mall-image-preview-main').evaluate(img => new URL(img.currentSrc).searchParams.get('slot')), 'detail-1')
    await assertTransparent(dialog.locator('.mall-image-preview-main'))
    await page.waitForFunction(() => [...document.querySelectorAll('.mall-image-preview-thumb img')]
      .every(img => img.complete && img.naturalWidth === 640))
    assert.ok(imageRequests.some(request => request.full))
    assert.ok(imageRequests.filter(request => request.full).every(request => request.slot === 'detail-1'),
      '只在放大时读取当前图片的原图，不预取其它原图')
    await dialog.getByRole('button',{name:'上一张',exact:true}).click()
    await page.waitForFunction(() => {
      const img = document.querySelector('.mall-image-preview-main')
      return img?.naturalWidth === 3200 && new URL(img.currentSrc).searchParams.get('slot') === 'cover'
    })
    await watchViewerSources()
    await dialog.getByRole('button',{name:'下一张',exact:true}).click()
    await page.waitForFunction(() => {
      const img = document.querySelector('.mall-image-preview-main')
      return img?.naturalWidth === 3200 && new URL(img.currentSrc).searchParams.get('slot') === 'detail-1'
    })
    const revisitSources = await page.evaluate(() => window.viewerSources)
    assert.ok(revisitSources.length > 0)
    assert.ok(revisitSources.every(url => new URL(url, origin).searchParams.get('variant') === 'original'),
      '回看已加载的图片时直接使用原图，不再切回白底缩略图')
    await assertTransparent(dialog.locator('.mall-image-preview-main'))
    await page.keyboard.press('Escape'); await dialog.waitFor({state:'hidden'})
    await page.getByRole('button',{name:'上一张图片',exact:true}).click({force:true})
    await checkMain(1600)
    assert.deepEqual(errors, [])
    await page.close()
  }
  for (const mode of ['local','missing-preview','broken-preview','broken-original']) {
    const {errors,imageRequests} = await open({mode})
    await checkMain(mode === 'broken-preview' ? 640 : 1600)
    if (mode === 'broken-preview') {
      await page.getByRole('button',{name:'下一张图片',exact:true}).click({force:true})
      await checkMain(640, 'detail-1')
    }
    assert.ok(!imageRequests.some(request => request.full), '普通主图不提前加载原图')
    await main().click()
    await page.waitForFunction(width => document.querySelector('.mall-image-preview-main')?.naturalWidth === width,
      mode === 'broken-preview' ? 640 : mode === 'broken-original' ? 1600 : 3200)
    assert.ok(imageRequests.filter(request => request.full).every(request => request.slot === (mode === 'broken-preview' ? 'detail-1' : 'cover')),
      '原图缺失或失败时保留已有图片，不加载其它原图')
    await page.keyboard.press('Escape')
    await page.getByRole('dialog').waitFor({state:'hidden'})
    assert.deepEqual(errors, [])
    await page.close()
  }
  {
    const {errors,imageRequests,pending,gate} = await open({mode:'slow'})
    await checkMain(640)
    await page.waitForFunction(() => document.querySelector('.gallery-main .el-image__inner')?.naturalWidth === 640)
    await page.getByRole('button',{name:'下一张图片',exact:true}).click({force:true})
    await checkMain(640, 'detail-1')
    await main().click()
    const dialog = page.getByRole('dialog')
    await dialog.waitFor()
    // Neither a slow detail derivative nor a slow original leaves the
    // viewer blank or prevents switching to another image and closing it.
    await page.waitForFunction(() => document.querySelector('.mall-image-preview-main')?.naturalWidth === 640)
    await dialog.getByRole('button',{name:'上一张',exact:true}).click()
    await page.waitForFunction(() => {
      const img = document.querySelector('.mall-image-preview-main')
      return img?.naturalWidth === 640 && new URL(img.currentSrc).searchParams.get('slot') === 'cover'
    })
    const deadline = Date.now() + 5000
    while (pending.filter(item => item.variant === 'original').length < 2 && Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 25))
    }
    assert.ok(pending.some(item => item.variant === 'original' && item.slot === 'cover'))
    // Finish the older picture last to exercise stale-request protection.
    gate.open = true
    for (const item of [...pending].reverse()) item.resolve()
    await page.waitForFunction(() => document.querySelector('.mall-image-preview-main')?.naturalWidth === 3200)
    assert.equal(await dialog.locator('.mall-image-preview-main').evaluate(img => new URL(img.currentSrc).searchParams.get('slot')), 'cover')
    await page.keyboard.press('Escape'); await dialog.waitFor({state:'hidden'})
    await checkMain(1600, 'detail-1')
    assert.ok(imageRequests.filter(request => request.full).every(request => ['cover', 'detail-1'].includes(request.slot)))
    assert.deepEqual(errors, [])
    await page.close()
  }
  {
    const {errors,pending,gate} = await open({mode:'slow'})
    await checkMain(640)
    await main().click()
    await page.getByRole('dialog').waitFor()
    await page.waitForFunction(() => document.querySelector('.mall-image-preview-main')?.naturalWidth === 640)
    const deadline = Date.now() + 5000
    while (!pending.some(item => item.variant === 'original') && Date.now() < deadline) {
      await new Promise(resolve => setTimeout(resolve, 25))
    }
    assert.ok(pending.some(item => item.variant === 'original'))
    await page.keyboard.press('Escape')
    await page.getByRole('dialog').waitFor({state:'hidden'})
    gate.open = true
    for (const item of pending) item.resolve()
    await checkMain(1600)
    assert.equal(await page.getByRole('dialog').count(), 0, '关闭后晚到的原图不能重新打开弹窗')
    assert.deepEqual(errors, [])
    await page.close()
  }
  const {errors,imageRequests} = await open({mode:'broken-all'})
  await page.locator('.gallery-main .gallery-pl').waitFor()
  assert.ok(imageRequests.length <= 6, '缩略图和清晰图失败时显示占位图，不能循环重试')
  assert.deepEqual(errors, [])
  console.log('商品图片通过：原图保留透明像素，回看已加载图片不再降级为白底缩略图；仅当前图片按需加载高清版本，慢请求/切图/关闭/失败回退均通过；覆盖三种屏幕尺寸。')
  if (process.env.KEEP_SCREENSHOTS) console.log('截图：' + join(cacheDir,'detail-clear-image.png'))
} catch (error) {
  await page?.screenshot({path:join(cacheDir,'failure.png'),animations:'disabled'})
  throw error
} finally {
  await browser?.close(); await server.close()
  if (!process.env.KEEP_SCREENSHOTS) await rm(cacheDir,{recursive:true,force:true})
}
