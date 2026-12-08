import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdir, mkdtemp, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

// Reuse the loopback fixture's real APIs, isolated SQLite and synthetic users.
const output = process.env.MALL_TEST_OUTPUT ? resolve(process.env.MALL_TEST_OUTPUT) : await mkdtemp(join(tmpdir(), 'mall-template-export-'))
await mkdir(output, { recursive: true })
const fixture = spawn(process.env.MALL_TEST_PYTHON || 'python3', [fileURLToPath(new URL('./word-attachments-fixture-server.py', import.meta.url))], {
  env: { ...process.env, MALL_TEST_OUTPUT: output }, stdio: ['ignore', 'pipe', 'pipe'],
})
let fixtureErrors = ''
fixture.stderr.on('data', data => { fixtureErrors += data })
process.on('exit', () => fixture.kill())
const info = await new Promise((resolveInfo, reject) => {
  let buffer = ''
  const timer = setTimeout(() => { fixture.kill(); reject(new Error(`Fixture startup timed out: ${fixtureErrors}`)) }, 60000)
  fixture.once('error', error => { clearTimeout(timer); reject(error) })
  fixture.once('exit', code => { clearTimeout(timer); reject(new Error(`Fixture exited ${code}: ${fixtureErrors}`)) })
  fixture.stdout.on('data', data => {
    buffer += data
    const line = buffer.split('\n').slice(0, -1).find(value => value.startsWith('{'))
    if (line) { clearTimeout(timer); resolveInfo(JSON.parse(line)) }
  })
})
const vite = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)), cacheDir: join(output, 'vite-cache'),
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
})
const results = []
let browser
try {
  await vite.listen()
  const origin = `http://127.0.0.1:${vite.httpServer.address().port}`
  const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  for (const testCase of info.cases) {
    const context = await browser.newContext({ viewport: { width: 1440, height: 960 } })
    const page = await context.newPage()
    page.setDefaultTimeout(20000)
    const errors = [], exportRequests = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const request = route.request(), url = new URL(request.url())
      if (!url.pathname.startsWith('/api/')) return route.continue()
      if (url.pathname === '/api/auth/session/validate') return route.fulfill({ json: { userId: 'word-test-owner', name: '附件隔离验收', sessionId: 'template-export-test', canUseSystemAdmin: true } })
      if (!url.pathname.startsWith('/api/maijie-mall/')) return route.fulfill({ json: { success: true, data: [] } })
      const response = await route.fetch({ url: info.origin + url.pathname + url.search, timeout: 20000 })
      if (url.pathname.includes('/exports/')) exportRequests.push({ path: url.pathname, revision: url.searchParams.get('_draft_revision'), status: response.status() })
      return route.fulfill({ response })
    })
    await page.goto(`${origin}/maijie-mall/#${testCase.path}`)
    const saved = () => page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor({ timeout: 60000 })
    const ready = async () => {
      await saved()
      if (testCase.project && !await page.locator('.solution-table').count()) await page.locator('.classroom-overview-table').getByText('教室一', { exact: true }).click()
      await page.locator('.solution-table').waitFor()
    }
    await ready()
    const quantity = page.locator('.summary-quantity-column').getByRole('spinbutton').first()
    const persisted = page.waitForResponse(response => response.url().includes(`${testCase.endpoint}/working-draft`) && response.request().method() === 'PUT' && response.ok())
    await quantity.fill('3.5'); await quantity.press('Tab')
    await persisted; await saved()
    for (const [index, viewport] of [{ width: 1440, height: 960 }, { width: 1920, height: 1080 }, { width: 1024, height: 768 }, { width: 390, height: 844 }].entries()) {
      await page.setViewportSize(viewport)
      await page.getByRole('button', { name: '导出 Excel', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '导出方案 Excel', exact: true })
      if (index % 2) await dialog.getByText('完整字段（含成本价）', { exact: true }).click()
      if (index === 2) await dialog.getByText('招标参数', { exact: true }).click()
      if (index === 3) await dialog.getByText('投标参数', { exact: true }).click()
      await page.screenshot({ path: join(output, `${testCase.key}-${viewport.width}.png`), animations: 'disabled' })
      const downloaded = page.waitForEvent('download')
      await dialog.getByRole('button', { name: '导出', exact: true }).click()
      const file = await downloaded
      assert.ok(file.suggestedFilename().endsWith('.xlsx'))
      await file.saveAs(join(output, `${testCase.key}-${viewport.width}.xlsx`))
      await dialog.waitFor({ state: 'hidden' })
      const actual = exportRequests.at(-1)
      assert.equal(actual.path, `/api/maijie-mall/exports/${testCase.scope ? 'solution-templates' : 'solutions'}/${testCase.id}`)
      assert.equal(actual.status, 200)
      assert.ok(actual.revision)
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
    }
    await page.reload(); await ready()
    assert.equal(Number(await page.locator('.summary-quantity-column').getByRole('spinbutton').first().inputValue()), 3.5)
    assert.deepEqual(errors, [])
    results.push({ name: testCase.key, status: 'passed', exports: exportRequests })
    console.log(JSON.stringify(results.at(-1)))
    await context.close()
  }
} finally {
  await writeFile(join(output, 'results.json'), JSON.stringify(results, null, 2))
  await browser?.close(); await vite.close(); fixture.kill()
}
assert.equal(results.length, 6)
console.log(`真实模板／方案导出联调通过：${output}`)
