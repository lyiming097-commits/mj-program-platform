import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-series-video-'))
const fixtureId = '/__series-video-fixture.js'
const fixture = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import * as icons from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import MallHome from '/src/pages/MallHome.vue'
const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: MallHome }] })
await router.push('/?category_id=3'); await router.isReady()
const app = createApp(MallHome)
for (const [name, icon] of Object.entries(icons)) app.component(name, icon)
app.use(createPinia()).use(router).use(ElementPlus).mount('#app')
window.__router = router
`
const server = await createServer({
  root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'series-video-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__series-video') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})

const playlist = [
  { title: '系列概览', body: '产品特点\n适用场景', url: '/__series-media/1.webm' },
  { title: '使用说明', body: '<b>正文按原文显示</b>', url: '/__series-media/2.webm' },
  { title: '维护说明', body: '维护和保养说明', url: '/__series-media/3.webm' },
]
const categories = [{ id: 1, name: '自制设备', children: [{ id: 2, name: '智能讲台系列产品', children: [
  { id: 3, name: '讲台系列产品', introduction_videos: playlist, introduction_files: [{ name: '旧文件.pdf', url: '/old.pdf' }], children: [] },
  { id: 4, name: '旧系列', introduction_video_url: '/__series-media/legacy.webm', introduction_videos: [], children: [] },
  { id: 5, name: '讲台显示器系列产品', introduction_videos: [], children: [] },
  { id: 6, name: '讲台系列产品', introduction_videos: [], children: [] },
] }] }]

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  // Generate a real, silent test video entirely in the browser. No live media
  // service or production account is used by this regression.
  const recorderPage = await browser.newPage()
  const base64Video = await recorderPage.evaluate(async () => {
    const canvas = document.createElement('canvas')
    canvas.width = 320; canvas.height = 180
    const context = canvas.getContext('2d')
    const stream = canvas.captureStream(10)
    const chunks = []
    const recorder = new MediaRecorder(stream, { mimeType: 'video/webm;codecs=vp8' })
    recorder.ondataavailable = event => chunks.push(event.data)
    const stopped = new Promise(resolve => { recorder.onstop = resolve })
    let frame = 0
    const timer = setInterval(() => {
      context.fillStyle = frame++ % 2 ? '#eff6ff' : '#2563eb'
      context.fillRect(0, 0, canvas.width, canvas.height)
    }, 100)
    recorder.start()
    await new Promise(resolve => setTimeout(resolve, 4000))
    recorder.stop(); await stopped
    clearInterval(timer); stream.getTracks().forEach(track => track.stop())
    const bytes = new Uint8Array(await new Blob(chunks).arrayBuffer())
    return btoa(String.fromCharCode(...bytes))
  })
  await recorderPage.close()
  const videoBody = Buffer.from(base64Video, 'base64')
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    return url.hostname === '127.0.0.1' ? route.continue() : route.abort()
  })
  await page.route('**/__series-media/**', route => route.fulfill({ contentType: 'video/webm', body: videoBody }))
  // The fixture runs at base '/', so serve the real packaged assets under
  // their production '/maijie-mall/' prefix without relying on SPA fallback.
  await page.route('**/maijie-mall/series-demo/*.webm', async route => {
    const filename = new URL(route.request().url()).pathname.split('/').at(-1)
    await route.fulfill({ contentType: 'video/webm', body: await readFile(join(root, 'public/series-demo', filename)) })
  })
  await page.route('**/api/maijie-mall/**', route => {
    const path = new URL(route.request().url()).pathname
    const data = path.endsWith('/categories') ? categories
      : path.endsWith('/products') ? { items: [], total: 0 }
        : path.endsWith('/mall-price-preference') ? { price_type: 'market_reference', price_label: '媒体价格' }
          : { items: [], total: 0 }
    return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true, data }) })
  })
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__series-video`)
  const trigger = page.getByRole('button', { name: '介绍视频', exact: true })
  const dialog = page.getByTestId('category-video-dialog')
  const player = dialog.locator('video')
  const heading = dialog.getByRole('heading', { level: 3 })
  async function playing(title) {
    await heading.filter({ hasText: title }).waitFor()
    await page.waitForFunction(() => {
      const video = document.querySelector('.category-video-dialog video')
      return video && video.readyState >= 3 && !video.paused
    })
  }
  async function finishVideo() {
    // MediaRecorder WebM can initially expose an infinite duration. Seek to
    // its recorded end and let the real media element emit `ended`.
    await player.evaluate(video => { video.currentTime = 3.95 })
  }
  await trigger.waitFor({ timeout: 15000 }).catch(async error => {
    console.error('页面异常：', errors)
    console.error('页面内容：', await page.locator('body').innerText())
    throw error
  })
  await trigger.click()
  await playing('系列概览')
  // Wait for the dialog entrance to settle before inspecting its appearance.
  await dialog.click({ position: { x: 20, y: 25 } })
  assert.equal(await page.getByRole('button', { name: '介绍文件', exact: true }).count(), 0)
  assert.equal(await page.locator('.third-option-media.is-file').count(), 0)
  assert.equal(await dialog.getByRole('navigation', { name: '系列介绍视频列表' }).textContent().then(text => text.includes('产品特点\n适用场景')), true)
  const bounds = await dialog.evaluate(element => {
    const list = element.querySelector('.category-video-list').getBoundingClientRect()
    const screen = element.querySelector('.category-video-player').getBoundingClientRect()
    return { listRight: list.right, playerLeft: screen.left, focused: element.contains(document.activeElement) }
  })
  assert.ok(bounds.playerLeft >= bounds.listRight, '视频列表必须在播放器左侧')
  assert.equal(bounds.focused, true)
  await page.screenshot({ path: join(cacheDir, 'series-video-desktop.png') })

  await finishVideo(); await playing('使用说明')
  assert.equal(await dialog.getByRole('button', { name: '播放 使用说明', exact: true }).getAttribute('aria-pressed'), 'true')
  assert.equal(await dialog.locator('.category-video-item-body b').count(), 0)
  await finishVideo(); await playing('维护说明')
  await finishVideo(); await dialog.getByText('全部视频已播放完。', { exact: true }).waitFor()
  assert.equal(await heading.textContent(), '维护说明')
  assert.equal(await player.evaluate(video => video.paused), true)

  await dialog.getByRole('button', { name: '播放 使用说明', exact: true }).click()
  await playing('使用说明')
  await player.evaluate(video => video.dispatchEvent(new Event('error')))
  await dialog.getByRole('alert').waitFor()
  await dialog.getByRole('button', { name: '重新播放', exact: true }).click()
  await playing('使用说明')

  await player.evaluate(video => { window.__closingVideo = video })
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })
  assert.equal(await page.evaluate(() => window.__closingVideo.paused), true, '关闭必须停止播放')
  assert.equal(await trigger.evaluate(button => button === document.activeElement), true, '关闭后焦点必须返回入口')

  // Reject one automatic play request, then verify recovery by a real click.
  await page.evaluate(() => {
    const original = HTMLMediaElement.prototype.play
    let rejectOnce = true
    HTMLMediaElement.prototype.play = function () {
      if (rejectOnce) { rejectOnce = false; return Promise.reject(new DOMException('blocked', 'NotAllowedError')) }
      return original.call(this)
    }
  })
  await trigger.click()
  await dialog.getByRole('button', { name: '开始播放', exact: true }).click()
  await playing('系列概览')

  const surface = await dialog.boundingBox()
  const inside = { x: surface.x + 30, y: surface.y + 25 }
  const outside = { x: 8, y: 8 }
  for (const [from, to] of [[inside, outside], [outside, inside]]) {
    await page.mouse.move(from.x, from.y); await page.mouse.down()
    await page.mouse.move(to.x, to.y, { steps: 5 }); await page.mouse.up()
    assert.equal(await dialog.isVisible(), true, '跨区域拖动不能关闭弹窗')
  }
  await page.mouse.click(outside.x, outside.y)
  await dialog.waitFor({ state: 'hidden' })

  await page.evaluate(() => window.__router.push('/?category_id=4'))
  await trigger.click(); await playing('系列介绍视频')
  assert.equal(await player.getAttribute('src'), '/__series-media/legacy.webm')
  await player.evaluate(video => { window.__closingVideo = video })
  await page.evaluate(() => window.__router.push('/?category_id=5'))
  await dialog.waitFor({ state: 'hidden' })
  assert.equal(await page.evaluate(() => window.__closingVideo.paused), true, '切换分类必须停止旧视频')
  await trigger.click(); await dialog.getByText('暂无介绍视频', { exact: true }).waitFor()
  assert.equal(await player.count(), 0)
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })

  // Play the shipped demonstration assets, not mocked media, for the empty
  // lectern series. Populated series above must continue to prefer archive data.
  await page.evaluate(() => window.__router.push('/?category_id=6'))
  await trigger.click(); await playing('演示｜讲台系列概览')
  assert.equal(await dialog.getByRole('navigation').getByRole('button').count(), 3)
  assert.equal(await player.getAttribute('src'), '/maijie-mall/series-demo/lectern-overview.webm')
  await dialog.click({ position: { x: 20, y: 25 } })
  await page.screenshot({ path: join(cacheDir, 'lectern-demo-desktop.png') })
  await player.evaluate(video => { video.currentTime = 7.95 })
  await playing('演示｜教学使用流程')
  await dialog.getByRole('button', { name: '播放 演示｜维护与保养', exact: true }).click()
  await playing('演示｜维护与保养')
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })

  await page.setViewportSize({ width: 1024, height: 768 })
  await page.evaluate(() => window.__router.push('/?category_id=3'))
  await trigger.click(); await playing('系列概览')
  assert.equal(await dialog.evaluate(element => {
    const box = element.getBoundingClientRect()
    return box.x >= 0 && box.right <= innerWidth && box.y >= 0 && box.bottom <= innerHeight
  }), true, '较小桌面窗口必须完整显示弹窗')
  await page.setViewportSize({ width: 390, height: 844 })
  assert.equal(await dialog.evaluate(element => element.scrollWidth <= element.clientWidth), true, '共享播放器窄屏不能横向溢出')
  assert.deepEqual(errors, [])
  console.log('系列介绍视频通过：真实/演示视频连续播放、点播、末尾停止、错误重试、自动播放受限恢复、停播与焦点、遮罩手势、旧数据、空状态及窗口适配。')
  if (process.env.KEEP_SCREENSHOTS) console.log('截图：' + join(cacheDir, 'series-video-desktop.png'))
} finally {
  await browser?.close()
  await server.close()
  // Screenshots are retained only when explicitly requested by the runner.
  if (!process.env.KEEP_SCREENSHOTS) await rm(cacheDir, { recursive: true, force: true })
}
