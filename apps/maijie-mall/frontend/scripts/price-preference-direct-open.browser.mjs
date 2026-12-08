import assert from 'node:assert/strict'
import { mkdir, mkdtemp, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const output = process.env.MALL_TEST_OUTPUT || await mkdtemp(join(tmpdir(), 'mall-price-direct-'))
await mkdir(output, { recursive: true })
const fixture = `
import { createApp, h, ref } from 'vue';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import Drawer from '/src/components/MallPricePreferenceDrawer.vue';
createApp({setup(){const open=ref(false);window.forceClose=()=>open.value=false;
return ()=>h('main',[h('button',{onClick:()=>open.value=true},'媒体价格'),
h(Drawer,{modelValue:open.value,'onUpdate:modelValue':value=>open.value=value,
onSaved:value=>window.saved=value})])}}).use(ElementPlus,{zIndex:3000}).mount('#app');`
const server = await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)), base: '/',
  cacheDir: await mkdtemp(join(tmpdir(), 'mall-price-vite-')),
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{ name: 'price-fixture', resolveId: id => id === '/__price.js' ? id : null,
    load: id => id === '/__price.js' ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req, res, next) => {
      if (req.url !== '/__price') return next()
      res.setHeader('Content-Type', 'text/html')
      res.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><div id="app"></div><script type="module" src="/__price.js"></script></html>')
    }) },
  }],
})
let browser
try {
  await server.listen()
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function setup(width, { failed = false, delay = 0, accessDelay = 0, type = 'market_reference' } = {}) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    const requests = [], errors = []
    page.on('pageerror', e => errors.push(e.message))
    page.on('requestfailed', r => console.log('Fixture request failed:', r.url(), r.failure()?.errorText))
    const preference = { price_type: type, configured: true,
      display_durations_minutes: { budget: 10, dealer: 20, salesperson: 30, a1: 40 } }
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const request = route.request(), endpoint = new URL(request.url()).pathname
      if (!endpoint.startsWith('/api/')) return route.continue()
      const payload = request.postDataJSON()
      requests.push({ endpoint, method: request.method(), payload })
      if (endpoint.endsWith('/mall-price-access')) {
        if (accessDelay) await new Promise(resolve => setTimeout(resolve, accessDelay))
        if (payload.password !== 'test-secret') return route.fulfill({ status: 403, json: { code: 'INVALID_PRICE_SETTINGS_PASSWORD' } })
        return route.fulfill({ json: { success: true, data: { preference: { ...preference,
          adjustments: { market_reference: 9, budget: 12.5, dealer: -3, salesperson: 4, a1: 5 } } } } })
      }
      assert.equal(endpoint, '/api/maijie-mall/mall-price-preference')
      if (request.method() === 'GET') {
        if (delay) await new Promise(resolve => setTimeout(resolve, delay))
        return route.fulfill({ status: failed ? 500 : 200, json: { success: !failed, data: preference } })
      }
      return route.fulfill({ json: { success: true, data: { ...preference, ...payload } } })
    })
    await page.goto(origin + '/__price')
    const entry = page.getByRole('button', { name: '媒体价格', exact: true })
    try { await entry.waitFor({ timeout: 15000 }) } catch {
      console.log('Retrying local fixture navigation after Vite startup/network failure')
      await page.reload()
      await entry.waitFor()
    }
    await entry.click()
    const drawer = page.getByRole('dialog', { name: '价格显示', exact: true })
    await drawer.waitFor()
    return { page, drawer, requests, errors }
  }
  for (const width of [1440, 1024, 390]) {
    const { page, drawer, requests, errors } = await setup(width)
    const save = drawer.getByRole('button', { name: '保存', exact: true })
    await save.waitFor({ state: 'visible' })
    await page.waitForFunction(() => !document.querySelector('[data-ai-action="mall.price-preference.save"]').disabled)
    assert.equal(await page.getByRole('dialog', { name: '验证价格设置密码' }).count(), 0)
    assert.equal(requests.some(r => r.endpoint.endsWith('/mall-price-access')), false)
    await drawer.getByRole('radio', { name: '预算价', exact: true }).press('Space')
    if (width < 768) {
      await drawer.getByRole('spinbutton', { name: '预算价显示时间（分钟）', exact: true }).fill('27')
      assert.equal(await drawer.getByRole('region', { name: '价格计算规则' }).isVisible(), true)
    } else {
      assert.equal(await drawer.getByLabel('验证密码', { exact: true }).count(), 0)
      assert.equal(await drawer.getByRole('button', { name: '设置', exact: true }).isVisible(), true)
      assert.equal(await drawer.getByText('修改价格，点击下方设置按钮进行密码验证。', { exact: true }).isVisible(), true)
      assert.equal(await drawer.getByRole('spinbutton').count(), 0)
      assert.equal(await drawer.getByRole('region', { name: '价格计算规则' }).count(), 0)
      assert.equal(await drawer.getByText('选择商城和购物车中显示的价格。', { exact: true }).isVisible(), true)
    }
    assert.equal(await drawer.getByRole('radio', { name: '预算价', exact: true }).isChecked(), true)
    assert.equal(await drawer.getByRole('radio', { name: '媒体价格', exact: true }).isChecked(), false)
    assert.equal(await drawer.locator('.price-option-row.selected').count(), 1)
    await page.waitForTimeout(200)
    await page.screenshot({ path: join(output, `direct-open-${width}.png`), fullPage: true })
    await save.click()
    await drawer.waitFor({ state: 'hidden' })
    const payload = requests.find(r => r.method === 'PUT').payload
    assert.equal(payload.price_type, 'budget')
    assert.equal(payload.display_durations_minutes.budget, width < 768 ? 27 : 10)
    assert.equal('access_password' in payload, false)
    assert.equal('adjustments' in payload, false)
    assert.deepEqual(errors, [])
    await page.close()
  }
  for (const width of [1440, 1024]) {
    const { page, drawer, requests, errors } = await setup(width)
    const save = drawer.getByRole('button', { name: '保存', exact: true })
    await page.waitForFunction(() => !document.querySelector('[data-ai-action="mall.price-preference.save"]').disabled)
    await drawer.getByRole('radio', { name: '经销商价', exact: true }).press('Space')
    await drawer.getByRole('button', { name: '取消', exact: true }).click()
    const confirm = page.getByRole('dialog', { name: '放弃未提交内容？' })
    await confirm.getByRole('button', { name: '继续编辑' }).click()
    const settings = drawer.getByRole('button', { name: '设置', exact: true })
    await settings.click()
    const prompt = page.getByRole('dialog', { name: '验证价格设置密码', exact: true })
    const password = prompt.getByLabel('访问密码', { exact: true })
    await password.waitFor()
    assert.equal(await prompt.getByText('价格档位和调整比例受密码保护。每次打开价格设置都需要输入访问密码。', { exact: true }).isVisible(), true)
    await page.waitForFunction(() => document.activeElement?.id === 'mall-price-settings-password')
    await password.fill('cancelled-secret')
    await password.press('Escape')
    await prompt.waitFor({ state: 'hidden' })
    await page.waitForFunction(() => document.activeElement?.textContent?.trim() === '设置')
    assert.equal(await drawer.isVisible(), true)
    assert.equal(await drawer.getByRole('radio', { name: '经销商价', exact: true }).isChecked(), true)
    assert.equal(requests.some(r => r.endpoint.endsWith('/mall-price-access')), false)
    await settings.click()
    await password.waitFor()
    assert.equal(await password.inputValue(), '')
    await password.fill('wrong')
    await prompt.getByRole('button', { name: '确认', exact: true }).click()
    await prompt.getByRole('alert').filter({ hasText: '访问密码不正确' }).waitFor()
    assert.equal(await drawer.getByRole('radio', { name: 'A1价格', exact: true }).count(), 0)
    await page.screenshot({ path: join(output, `password-error-${width}.png`), fullPage: true })
    await password.fill('test-secret')
    await password.press('Enter')
    await prompt.waitFor({ state: 'hidden' })
    await drawer.getByRole('radio', { name: 'A1价格', exact: true }).waitFor()
    assert.equal(await drawer.getByText('修改价格，点击下方设置按钮进行密码验证。', { exact: true }).count(), 0)
    await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label') === '媒体价格调整比例')
    assert.equal(await drawer.getByRole('radio', { name: '经销商价', exact: true }).isVisible(), true)
    assert.equal(await drawer.getByRole('radio', { name: '预算价', exact: true }).isVisible(), true)
    assert.equal(await drawer.getByRole('radio', { name: '经销商价', exact: true }).isChecked(), true)
    assert.equal(await drawer.getByRole('spinbutton', { name: '预算价显示时间（分钟）', exact: true }).count(), 0)
    assert.equal(await drawer.getByRole('spinbutton', { name: '经销商价显示时间（分钟）', exact: true }).count(), 0)
    assert.equal(await drawer.getByRole('spinbutton', { name: '出厂价显示时间（分钟）', exact: true }).inputValue(), '30')
    assert.equal(await drawer.getByRole('spinbutton', { name: 'A1价格显示时间（分钟）', exact: true }).inputValue(), '40')
    const salespersonRow = drawer.getByRole('radio', { name: '出厂价', exact: true })
      .locator('xpath=ancestor::*[contains(concat(" ", normalize-space(@class), " "), " price-option-row ")][1]')
    const [rowBox, adjustmentBox, durationBox] = await Promise.all([
      salespersonRow.boundingBox(),
      salespersonRow.locator('.price-adjustment-field').boundingBox(),
      salespersonRow.locator('.price-duration-field').boundingBox(),
    ])
    assert.ok(rowBox && adjustmentBox && durationBox)
    assert.ok(Math.abs(adjustmentBox.y - durationBox.y) <= 1, '调整和时长应位于同一行的两列')
    assert.ok(durationBox.x > adjustmentBox.x + adjustmentBox.width, '时长列应位于调整列右侧')
    assert.ok(durationBox.x + durationBox.width <= rowBox.x + rowBox.width + 1, '两列控件不得溢出价格行')
    assert.equal(await drawer.getByRole('region', { name: '价格计算规则' }).isVisible(), true)
    assert.equal(await drawer.getByRole('spinbutton', { name: '出厂价调整比例' }).inputValue(), '4.00')
    await drawer.getByRole('radio', { name: 'A1价格', exact: true }).press('Space')
    await page.waitForTimeout(200)
    await page.screenshot({ path: join(output, `verified-desktop-${width}.png`), fullPage: true })
    await save.click()
    await drawer.waitFor({ state: 'hidden' })
    const payload = requests.find(r => r.method === 'PUT').payload
    assert.deepEqual(payload.display_durations_minutes, { budget: 10, dealer: 20, salesperson: 30, a1: 40 })
    assert.equal(payload.access_password, 'test-secret')
    assert.equal(payload.adjustments.budget, 12.5)
    assert.equal(payload.adjustments.dealer, -3)
    assert.equal(payload.price_type, 'a1')
    assert.deepEqual(errors, [])
    await page.close()
  }
  {
    const { page, drawer, requests, errors } = await setup(1440, { accessDelay: 800 })
    const settings = drawer.getByRole('button', { name: '设置', exact: true })
    await settings.click()
    const prompt = page.getByRole('dialog', { name: '验证价格设置密码', exact: true })
    const password = prompt.getByLabel('访问密码', { exact: true })
    await password.fill('test-secret')
    await password.press('Enter')
    await page.waitForTimeout(100)
    await page.keyboard.press('Escape')
    assert.equal(await prompt.isVisible(), true, '验证中 Escape 不关闭密码框')
    assert.equal(await prompt.getByRole('button', { name: '取消', exact: true }).isDisabled(), true)
    await page.evaluate(() => window.forceClose())
    await drawer.waitFor({ state: 'hidden' })
    await page.getByRole('button', { name: '媒体价格', exact: true }).click()
    await settings.waitFor()
    await page.waitForTimeout(850)
    assert.equal(await drawer.getByRole('radio', { name: 'A1价格', exact: true }).count(), 0, '旧请求不会解锁重新打开的抽屉')
    assert.equal(requests.filter(r => r.endpoint.endsWith('/mall-price-access')).length, 1)
    await settings.click()
    await password.waitFor()
    assert.equal(await password.inputValue(), '')
    assert.deepEqual(errors, [])
    await page.close()
  }
  {
    const { page, drawer, errors } = await setup(390)
    assert.equal(await drawer.getByRole('button', { name: '设置', exact: true }).count(), 0)
    const password = drawer.getByLabel('验证密码', { exact: true })
    await password.fill('test-secret')
    await drawer.getByRole('button', { name: '验证', exact: true }).click()
    await drawer.getByRole('radio', { name: 'A1价格', exact: true }).waitFor()
    assert.equal(await drawer.getByRole('radio', { name: '预算价', exact: true }).isVisible(), true)
    assert.equal(await drawer.getByRole('radio', { name: '经销商价', exact: true }).isVisible(), true)
    assert.equal(await drawer.getByRole('spinbutton', { name: '预算价显示时间（分钟）', exact: true }).isVisible(), true)
    assert.equal(await drawer.getByRole('spinbutton', { name: '出厂价显示时间（分钟）', exact: true }).isVisible(), true)
    assert.equal(await drawer.getByRole('spinbutton', { name: 'A1价格显示时间（分钟）', exact: true }).isVisible(), true)
    assert.deepEqual(errors, [])
    await page.close()
  }
  {
    const { page, drawer, requests } = await setup(1024, { failed: true })
    await drawer.getByRole('alert').filter({ hasText: '加载失败' }).waitFor()
    assert.equal(await drawer.getByRole('button', { name: '保存', exact: true }).isDisabled(), true)
    await drawer.getByRole('button', { name: '取消', exact: true }).click()
    assert.equal(requests.some(r => r.method === 'PUT'), false)
    await page.close()
  }
  {
    const { page, drawer } = await setup(1440, { delay: 700 })
    await drawer.getByRole('button', { name: '取消', exact: true }).click()
    await drawer.waitFor({ state: 'hidden' })
    await page.waitForTimeout(800)
    assert.equal(await drawer.isVisible(), false)
    await page.close()
  }
  {
    const { page, drawer } = await setup(1440, { type: 'a1' })
    await drawer.getByRole('status').filter({ hasText: '当前显示 A1' }).waitFor()
    await drawer.getByRole('button', { name: '保存', exact: true }).click()
    await drawer.getByRole('alert').filter({ hasText: '请先点击“设置”验证密码' }).waitFor()
    await page.close()
  }
  await writeFile(join(output, 'result.json'), JSON.stringify({ passed: true, widths: [1440, 1024, 390] }, null, 2))
  console.log(`PASS: direct price settings, protected adjustments, error/close/dirty states. Evidence: ${output}`)
} finally {
  await browser?.close()
  await server.close()
}
