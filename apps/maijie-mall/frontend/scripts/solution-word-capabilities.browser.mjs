import assert from 'node:assert/strict'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-word-capabilities-'))
const output = process.env.MALL_TEST_OUTPUT ? resolve(process.env.MALL_TEST_OUTPUT) : cacheDir
await mkdir(output, { recursive: true })
const fixtureId = '/__word-capabilities.js'
const fixture = `
import { createApp, h } from 'vue';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import WordAttachments from '/src/components/solution/SolutionWordAttachments.vue';
import { WORD_DOCUMENT_TYPES } from '/src/utils/solutionWordAttachments.js';
createApp({render:()=>h('main',WORD_DOCUMENT_TYPES.map(type=>h(WordAttachments,{
 documentType:type.key, objectId:1, templateMode:true, roomName:'隔离测试教室',
 prepareUpload:async()=>1,
})))}).use(ElementPlus).mount('#app');
`
const server = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)), cacheDir, base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'word-capabilities-fixture', resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__word-capabilities') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end(`<div id="app"></div><script type="module" src="${fixtureId}"></script>`)
      })
    },
  }],
})
const results = []
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__word-capabilities`
  for (const viewport of [{ width: 1440, height: 960 }, { width: 390, height: 844 }]) {
    const page = await browser.newPage({ viewport })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    let status = 405
    let requests = 0
    await page.route('**/api/maijie-mall/solution-templates/1/word-attachments', route => {
      assert.equal(route.request().method(), 'GET')
      requests++
      return route.fulfill({ status, json: status === 200
        ? { success: true, data: { document_types: ['application', 'construction'], default_document_type: 'application' } }
        : { success: false, code: status === 405 ? 'METHOD_NOT_ALLOWED' : 'SERVICE_UNAVAILABLE', message: status === 405 ? '请求方法不受支持' : '隔离测试：服务暂不可用' },
      })
    })
    await page.goto(url)
    for (const label of ['方案申报书', '建设方案']) {
      const trigger = page.getByRole('button', { name: label, exact: true })
      const dialog = page.getByRole('dialog', { name: `隔离测试教室 · ${label}`, exact: true })
      status = 405
      await trigger.click()
      await dialog.getByText('附件分类上传待发布后启用，已有文档可预览、下载和移除。', { exact: true }).waitFor()
      assert.equal(await page.getByText('请求方法不受支持', { exact: true }).count(), 0, '405 compatibility checks must not trigger a global error toast')
      assert.equal(await dialog.locator('input[type=file]').count(), 0, 'old backend must not accept a misclassified upload')
      await page.waitForFunction(() => !document.querySelector('.dialog-fade-enter-active, .dialog-fade-leave-active'))
      await page.screenshot({ path: join(output, `legacy-${label === '方案申报书' ? 'application' : 'construction'}-${viewport.width}.png`) })
      await dialog.getByRole('button', { name: '关闭', exact: true }).click()
      await dialog.waitFor({ state: 'hidden' })
      await page.waitForFunction(name => document.activeElement?.getAttribute('aria-label') === name, label)

      status = 503
      await trigger.click()
      await dialog.getByRole('alert').getByText('隔离测试：服务暂不可用', { exact: true }).waitFor()
      await page.getByText('隔离测试：服务暂不可用', { exact: true }).first().waitFor()
      assert.equal(await dialog.locator('input[type=file]').count(), 0)
      status = 200
      await dialog.getByRole('button', { name: '重试上传检查', exact: true }).click()
      await dialog.locator('input[type=file]').waitFor({ state: 'attached' })
      assert.equal(await dialog.getByRole('alert').count(), 0, 'retry clears the inline error')
      await dialog.getByRole('button', { name: '关闭', exact: true }).click()
      await dialog.waitFor({ state: 'hidden' })
      results.push({ viewport, label, legacy405WithoutToast: true, uploadBlockedForLegacy: true, failureRetry: true, readyUploadVisible: true })
    }
    assert.equal(requests, 6)
    assert.deepEqual(errors, [])
    await page.close()
  }
  console.log(`Passed ${results.length} desktop/mobile Word capability checks. Evidence: ${output}`)
} finally {
  await writeFile(join(output, 'capability-results.json'), JSON.stringify(results, null, 2) + '\n')
  await browser?.close()
  await server.close()
  if (!process.env.MALL_TEST_OUTPUT) await rm(cacheDir, { recursive: true, force: true })
  else if (output !== cacheDir) await rm(cacheDir, { recursive: true, force: true })
}
