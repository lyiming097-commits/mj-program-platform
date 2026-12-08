import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdtemp, mkdir, readFile, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const output = process.env.MALL_TEST_OUTPUT ? resolve(process.env.MALL_TEST_OUTPUT) : await mkdtemp(join(tmpdir(), 'mall-word-browser-'))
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
const vite = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({
  root: fileURLToPath(new URL('../', import.meta.url)), cacheDir: join(output, 'vite-cache'),
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null,
    proxy: { '/api/maijie-mall': { target: info.origin, changeOrigin: true, headers: { 'X-Review-User': 'owner' } } },
  },
})
await vite?.listen()
const origin = process.env.MALL_FRONTEND_ORIGIN || `http://127.0.0.1:${vite.httpServer.address().port}`
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
const results = []
const documentLabels = ['方案申报书', '建设方案']
const designLabels = ['效果图', '系统拓扑', '强电接线图', '弱电接线图']
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jT1kAAAAASUVORK5CYII=', 'base64')
const viewports = [{ width: 1440, height: 960 }, { width: 1920, height: 1080 }, { width: 1024, height: 768 }, { width: 390, height: 844 }]
console.log(`Word attachment artifacts: ${output}`)

async function open(scenario, { reader = false, viewport = viewports[0], legacyTemplate = false } = {}) {
  const context = await browser.newContext({ viewport })
  const page = await context.newPage()
  page.setDefaultTimeout(20000)
  const state = { delayUpload: null, failUpload: false, failSave: false, failPreview: false, legacyBackend: false, legacyTemplate, writes: 0 }
  const errors = []
  const diagnostics = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') diagnostics.push(message.text()) })
  page.on('requestfailed', request => diagnostics.push(`${request.url()}: ${request.failure()?.errorText}`))
  await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
  await page.route('**/maijie-mall-media/**', async route => {
    const url = new URL(route.request().url())
    const response = await context.request.get(info.origin + url.pathname, {
      headers: { 'X-Review-User': reader ? 'reader' : 'owner' },
    })
    await route.fulfill({ response })
  })
  await page.route('**/api/**', async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname.replace('/api/maijie-mall', '')
    if (url.pathname.startsWith('/api/maijie-mall/') && ['POST', 'PUT', 'DELETE'].includes(request.method())) state.writes++
    if (!url.pathname.startsWith('/api/')) return route.continue()
    if (url.pathname === '/api/auth/session/validate') return route.fulfill({ json: { userId: `word-test-${reader ? 'reader' : 'owner'}`, name: '附件隔离验收', sessionId: 'isolated', canUseSystemAdmin: !reader } })
    const relevant = /^\/(auth\/me|upload\/product-file$|media\/|opportunities\/\d+$|solutions\/\d+(?:$|\/working-draft$|\/word-attachments|\/versions$|\/auxiliary-fees$)|solution-templates\/\d+(?:$|\/working-draft$|\/word-attachments))/.test(path)
    if (!url.pathname.startsWith('/api/maijie-mall/') || !relevant) return route.fulfill({ json: { success: true, data: [] } })
    if (path.endsWith('/word-attachments') && request.method() === 'GET' && state.legacyBackend) return route.fulfill({ status: 405, json: { success: false, code: 'METHOD_NOT_ALLOWED', message: '请求方法不受支持' } })
    if (path.endsWith('/word-attachments') && request.method() === 'POST') {
      if (state.delayUpload) await state.delayUpload
      if (state.failUpload) return route.fulfill({ status: 503, json: { success: false, message: '隔离测试：上传失败，请重试' } })
      // Exercise the browser's original multipart upload via the local proxy.
      if (vite && !reader) return route.continue()
    }
    if (path === '/upload/product-file' && request.method() === 'POST' && vite && !reader) return route.continue()
    if (path.endsWith('/working-draft') && request.method() === 'PUT' && state.failSave) return route.fulfill({ status: 409, json: { success: false, code: 'WORKING_DRAFT_CONFLICT', message: '隔离测试：草稿冲突' } })
    if (path.endsWith('/preview') && state.failPreview) return route.fulfill({ status: 504, json: { success: false, message: 'Word 预览转换超时，请重试或下载原文件' } })
    try {
      let response
      if (path === '/upload/product-file' && request.method() === 'POST') {
        const name = request.postDataBuffer().toString('utf8').match(/filename="([^"]+)"/)[1]
        assert.ok(designLabels.some(label => `${label}.png` === name))
        response = await context.request.post(info.origin + url.pathname, {
          headers: { 'X-Review-User': reader ? 'reader' : 'owner' },
          multipart: { file: { name, mimeType: 'image/png', buffer: png } },
        })
      } else if (path.endsWith('/word-attachments') && request.method() === 'POST') {
        // Chromium interception omits file-backed body bytes. Rehydrate only our
        // known synthetic fixtures; validation/storage/conversion use real APIs.
        const body = request.postDataBuffer().toString('utf8')
        const name = body.match(/filename="([^"]+)"/)[1]
        assert.ok(['方案说明.docx', '旧版方案.doc'].includes(name))
        const revision = body.match(/name="_draft_revision"\r\n\r\n([^\r\n]*)/)[1]
        const documentType = body.match(/name="document_type"\r\n\r\n([^\r\n]*)/)[1]
        response = await context.request.post(info.origin + url.pathname, {
          headers: { 'X-Review-User': reader ? 'reader' : 'owner' }, timeout: 90000,
          multipart: { _draft_revision: revision, document_type: documentType, file: { name, mimeType: name.endsWith('.docx') ? 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' : 'application/msword', buffer: await readFile(join(info.files, name)) } },
        })
      } else {
        response = await route.fetch({ url: info.origin + url.pathname + url.search, headers: { ...request.headers(), 'X-Review-User': reader ? 'reader' : 'owner' }, timeout: 90000 })
      }
      if (state.legacyTemplate && path === scenario.endpoint && request.method() === 'GET') {
        const body = await response.json()
        delete body.data.attachment_scope
        const payload = body.data.payload
        payload.roomWordAttachments = { 教室一: payload.templateWordAttachments, 教室二: payload.templateWordAttachments }
        payload.roomDesignDocuments = { 教室一: payload.templateDesignDocuments, 教室二: payload.templateDesignDocuments }
        delete payload.templateWordAttachments
        delete payload.templateDesignDocuments
        await route.fulfill({ response, json: body })
      } else await route.fulfill({ response })
    } catch (error) {
      if (!page.isClosed()) throw error
    }
  })
  await page.goto(`${origin}/maijie-mall/#${scenario.path}`)
  try {
    await page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor({ timeout: 60000 })
  } catch (error) {
    await page.screenshot({ path: join(output, 'load-failure.png') })
    await writeFile(join(output, 'load-failure.txt'), JSON.stringify({ errors, diagnostics, dom: await page.locator('body').ariaSnapshot(), fixtureErrors }, null, 2))
    throw error
  }
  return { context, page, scenario, state, errors, reader }
}

async function selectRoom(page, name = '教室一') {
  const row = page.locator('.classroom-overview-room-row').filter({ has: page.getByText(name, { exact: true }) })
  if (!await row.count()) await page.locator('.classroom-overview-room-row.active').getByRole('button', { name: '收起', exact: true }).click()
  if ((await row.getAttribute('class'))?.includes('active')) return
  await row.getByRole('rowheader').getByText(name, { exact: true }).click()
}
async function attachments(x, label = '方案申报书', room = '教室一') {
  await x.page.getByRole('button', { name: label, exact: true }).click()
  const dialog = x.page.getByRole('dialog', { name: x.scenario.scope === 'company' ? `模板 · ${label}`
    : x.scenario.project ? `${room} · ${label}` : label, exact: true })
  await dialog.waitFor()
  await settledDialogs(x.page)
  if (!x.reader && !x.state.legacyBackend && !x.state.legacyTemplate) await dialog.locator('input[type=file]').waitFor({ state: 'attached' })
  return dialog
}
async function settledDialogs(page) { await page.waitForFunction(() => !document.querySelector('.dialog-fade-enter-active, .dialog-fade-leave-active')) }
async function closeList(dialog) { await dialog.getByRole('button', { name: '关闭', exact: true }).click(); await dialog.waitFor({ state: 'hidden' }) }
async function waitSaved(page) { await page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor() }
async function preview(x, dialog, name, screenshot) {
  await dialog.locator('.solution-word-actions').getByRole('button', { name: `预览 ${name}`, exact: true }).click()
  const viewer = x.page.getByRole('dialog', { name: `Word 预览 · ${name}`, exact: true })
  await viewer.locator('canvas').waitFor({ timeout: 90000 })
  await viewer.getByText('1 / 3', { exact: true }).waitFor()
  await settledDialogs(x.page)
  if (screenshot) await x.page.screenshot({ path: join(output, screenshot) })
  await viewer.getByRole('button', { name: '下一页', exact: true }).click()
  await viewer.getByText('2 / 3', { exact: true }).waitFor()
  await x.page.keyboard.press('Escape')
  await viewer.waitFor({ state: 'hidden' })
  assert.equal(await dialog.isVisible(), true, 'Escape closes only the top preview')
  await x.page.waitForFunction(() => document.activeElement?.getAttribute('aria-label')?.startsWith('预览 '))
}
async function withinViewport(page, locator) {
  await settledDialogs(page)
  const surface = await locator.locator('.el-dialog').count() ? locator.locator('.el-dialog') : locator
  const bounds = await surface.boundingBox(), viewport = page.viewportSize()
  assert.ok(bounds.x >= -1 && bounds.y >= -1 && bounds.x + bounds.width <= viewport.width + 1 && bounds.y + bounds.height <= viewport.height + 1, JSON.stringify({ bounds, viewport }))
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'page must not overflow horizontally')
}
async function api(path, { method = 'GET', data, reader = false } = {}) {
  const response = await fetch(info.origin + '/api/maijie-mall' + path, { method, headers: { 'Content-Type': 'application/json', 'X-Review-User': reader ? 'reader' : 'owner' }, body: data === undefined ? undefined : JSON.stringify(data) })
  const body = await response.json()
  assert.ok(response.ok, JSON.stringify(body))
  return body.data
}

async function exerciseDesignDocuments(x) {
  const { page, scenario } = x
  const shared = scenario.scope === 'company'
  const dialogFor = label => page.getByRole('dialog', { name: `${shared ? '模板' : '教室一'} · ${label}`, exact: true })
  for (const label of designLabels) {
    await page.getByRole('button', { name: label, exact: true }).click()
    const dialog = dialogFor(label)
    await dialog.locator('input[type=file]').setInputFiles({ name: `${label}.png`, mimeType: 'image/png', buffer: png })
    await dialog.locator('figure').waitFor()
    await waitSaved(page)
    await closeList(dialog)
  }
  if (!scenario.singleClassroom) {
    await selectRoom(page, '教室二')
    await page.getByRole('button', { name: '效果图', exact: true }).click()
    const dialog = page.getByRole('dialog', { name: `${shared ? '模板' : '教室二'} · 效果图`, exact: true })
    await dialog.waitFor()
    assert.equal(await dialog.locator('figure').count(), shared ? 1 : 0)
    await closeList(dialog)
    // Shared files must also open from the classroom overview.
    if (shared) {
      await page.locator('.classroom-overview-room-row.active').getByRole('button', { name: '收起', exact: true }).click()
      await page.getByRole('button', { name: '效果图', exact: true }).click()
      await dialogFor('效果图').locator('figure').waitFor()
      await closeList(dialogFor('效果图'))
    }
    await selectRoom(page)
  }
  await page.reload()
  await waitSaved(page)
  if (!scenario.singleClassroom) await selectRoom(page)
  for (const label of designLabels) {
    await page.getByRole('button', { name: label, exact: true }).click()
    const dialog = dialogFor(label)
    await dialog.locator('figure').waitFor()
    if (shared && label === '效果图') {
      for (const viewport of viewports.filter(value => value.width > 600)) {
        await page.setViewportSize(viewport)
        await withinViewport(page, dialog)
        await page.screenshot({ path: join(output, `shared-drawings-${viewport.width}.png`) })
      }
      await page.setViewportSize(viewports[0])
      await dialog.getByRole('button', { name: '预览效果图.png', exact: true }).press('Enter')
      await page.locator('.el-image-viewer__wrapper').waitFor()
      await page.keyboard.press('Escape')
      await page.locator('.el-image-viewer__wrapper').waitFor({ state: 'hidden' })
    }
    await closeList(dialog)
  }
}

let current
try {
  for (const scenario of info.cases) {
    current = await open(scenario)
    const { page } = current
    if (scenario.project && !scenario.singleClassroom) {
      await page.getByRole('button', { name: '方案申报书', exact: true }).click()
      if (scenario.scope === 'company') {
        const shared = page.getByRole('dialog', { name: '模板 · 方案申报书', exact: true })
        await shared.waitFor()
        await closeList(shared)
      } else await page.getByText('请先选择一个教室，再查看方案申报书', { exact: true }).waitFor()
      await selectRoom(page)
    }
    let dialog = await attachments(current)
    await dialog.locator('input[type=file]').setInputFiles([join(info.files, '方案说明.docx'), join(info.files, '旧版方案.doc')])
    await dialog.locator('.solution-word-list li').nth(1).waitFor()
    await page.waitForFunction(() => !document.querySelector('.solution-detail')?.inert)
    await waitSaved(page)
    const isMain = scenario.key === 'company-project'
    await preview(current, dialog, '方案说明.docx', isMain ? 'desktop-word-preview.png' : null)
    await preview(current, dialog, '旧版方案.doc')
    const download = page.waitForEvent('download')
    await dialog.getByRole('button', { name: '下载 方案说明.docx', exact: true }).click()
    const downloaded = await download
    const destination = join(output, `${scenario.key}-download.docx`)
    await downloaded.saveAs(destination)
    assert.deepEqual(await readFile(destination), await readFile(join(info.files, '方案说明.docx')))
    await closeList(dialog)
    dialog = await attachments(current, '建设方案')
    await dialog.getByText('暂无建设方案，可上传 Word 文档', { exact: true }).waitFor()
    await dialog.locator('input[type=file]').setInputFiles([join(info.files, '方案说明.docx'), join(info.files, '旧版方案.doc')])
    await dialog.locator('.solution-word-list li').nth(1).waitFor()
    await page.waitForFunction(() => !document.querySelector('.solution-detail')?.inert)
    await waitSaved(page)
    if (isMain) await preview(current, dialog, '方案说明.docx', 'construction-preview.png')
    await closeList(dialog)
    await page.reload()
    await waitSaved(page)
    if (scenario.project && !scenario.singleClassroom) await selectRoom(page)
    for (const viewport of viewports) {
      await page.setViewportSize(viewport)
      assert.equal(await page.getByRole('button', { name: '方案附件', exact: true }).count(), 0)
      for (const label of documentLabels) {
        const trigger = page.getByRole('button', { name: label, exact: true })
        await trigger.scrollIntoViewIfNeeded()
        await withinViewport(page, trigger)
        assert.equal((await trigger.innerText()).replace(/\s/g, ''), `${label}2`, 'counts belong to each entry')
        dialog = await attachments(current, label)
        assert.equal(await dialog.locator('.solution-word-list li').count(), 2)
        await withinViewport(page, dialog)
        if (isMain) {
          await page.screenshot({ path: join(output, `${label === '建设方案' ? 'construction' : 'application'}-${viewport.width}.png`) })
          if (viewport.width === 390 && label === '方案申报书') await preview(current, dialog, '方案说明.docx', 'mobile-word-preview.png')
        }
        await closeList(dialog)
        await page.waitForFunction(name => document.activeElement?.getAttribute('aria-label') === name, label)
      }
      if (isMain) await page.screenshot({ path: join(output, `entries-${viewport.width}.png`) })
    }
    await page.setViewportSize(viewports[0])
    if (scenario.project) await exerciseDesignDocuments(current)
    if (scenario.project && !scenario.singleClassroom) {
      await selectRoom(page, '教室二')
      for (const label of documentLabels) {
        const second = await attachments(current, label, '教室二')
        if (scenario.scope === 'company') assert.equal(await second.locator('.solution-word-list li').count(), 2, 'company files are shared across rooms')
        else await second.getByText(`暂无${label}，可上传 Word 文档`, { exact: true }).waitFor()
        await closeList(second)
      }
      await selectRoom(page)
    }
    if (isMain) {
      await page.getByRole('button', { name: '效果图', exact: true }).click()
      const drawings = page.getByRole('dialog', { name: '模板 · 效果图', exact: true })
      await drawings.getByRole('button', { name: '移除效果图.png', exact: true }).click()
      const remove = page.getByRole('dialog', { name: '移除图片', exact: true })
      await remove.getByText('将此图片从当前模板移除？所有教室将不再显示此图片，已复制的模板和方案不受影响。', { exact: true }).waitFor()
      await remove.getByRole('button', { name: '取消', exact: true }).click()
      assert.equal(await drawings.locator('figure').count(), 1)
      await drawings.getByRole('button', { name: '移除效果图.png', exact: true }).click()
      await remove.getByRole('button', { name: '移除', exact: true }).click()
      await drawings.getByText('暂无效果图，可上传多张图片', { exact: true }).waitFor()
      await waitSaved(page)
      await closeList(drawings)
      if (!scenario.singleClassroom) await selectRoom(page, '教室二')
      await page.getByRole('button', { name: '效果图', exact: true }).click()
      await drawings.getByText('暂无效果图，可上传多张图片', { exact: true }).waitFor()
      await closeList(drawings)
      if (!scenario.singleClassroom) await selectRoom(page)
    }
    if (isMain) {
      await page.locator('.classroom-overview-room-row').filter({ has: page.getByText('教室一', { exact: true }) }).getByRole('button', { name: '复制教室', exact: true }).click()
      const copy = page.getByRole('dialog', { name: '复制教室', exact: true })
      await copy.getByRole('textbox').fill('教室副本')
      await copy.getByRole('button', { name: '确认复制', exact: true }).click()
      await page.getByRole('button', { name: '修改教室名称', exact: true }).click()
      const rename = page.getByRole('dialog', { name: '修改教室名称', exact: true })
      await rename.getByRole('textbox').fill('重命名教室')
      await rename.getByRole('button', { name: '确认修改', exact: true }).click()
      await waitSaved(page)
      const draft = await api(scenario.endpoint + '/working-draft')
      assert.equal(draft.payload.templateWordAttachments.length, 4)
      assert.equal(draft.payload.roomWordAttachments, undefined, 'room copies and renames must not split company attachments')
      await selectRoom(page)
    }
    if (scenario.scope) {
      await page.getByRole('button', { name: /^保存模板/ }).click()
      await page.getByText('模板已保存', { exact: true }).waitFor()
    } else {
      await page.getByRole('button', { name: /^保存为新版本/ }).click()
      const prompt = page.getByRole('dialog', { name: '保存新版本', exact: true })
      await prompt.getByRole('textbox').fill('隔离验收：保存 Word 附件')
      await prompt.getByRole('button', { name: '生成版本', exact: true }).click()
      await page.waitForURL(url => !url.hash.endsWith(`/solution/${scenario.id}`))
      await waitSaved(page)
      scenario.path = page.url().split('#')[1]
      scenario.endpoint = `/solutions/${scenario.path.match(/\/solution\/(\d+)/)[1]}`
      scenario.id = Number(scenario.endpoint.split('/').at(-1))
    }
    const saved = await api(scenario.endpoint)
    const map = scenario.scope ? saved.payload.roomWordAttachments : Object.fromEntries(Object.entries(saved.classroom_configs).map(([name, config]) => [name, config.word_attachments]))
    const savedFiles = scenario.scope === 'company' ? saved.payload.templateWordAttachments : map[scenario.project ? '教室一' : '未分组']
    assert.equal(savedFiles.length, 4)
    assert.equal(savedFiles.filter(file => file.document_type === 'application').length, 2)
    assert.equal(savedFiles.filter(file => file.document_type === 'construction').length, 2)
    const savedProduct = (scenario.scope ? saved.payload.items : saved.items).find(item => item.snapshot_json?.name === '教学设备 1')
    assert.equal(Number(savedProduct.quantity), 2)
    assert.equal(Number(savedProduct.unit_price), 100)
    assert.deepEqual(current.errors, [])
    results.push({ name: scenario.key, status: 'passed', viewports, documentTypes: documentLabels, actualWordFormats: ['doc', 'docx'], pdfPages: 3 })
    console.log(JSON.stringify(results.at(-1)))
    await current.context.close()
  }

  const scenario = info.cases.find(value => value.key === 'company-project')
  current = await open(scenario)
  let dialog
  await selectRoom(current.page)
  dialog = await attachments(current)
  await dialog.locator('input[type=file]').setInputFiles({ name: '禁止上传.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4') })
  await dialog.getByRole('alert').getByText('仅支持上传 .doc、.docx Word 文档', { exact: true }).waitFor()
  let release
  current.state.delayUpload = new Promise(resolveUpload => { release = resolveUpload })
  await dialog.locator('input[type=file]').setInputFiles(join(info.files, '方案说明.docx'))
  await dialog.getByRole('status').waitFor()
  await current.page.waitForFunction(() => document.querySelector('.solution-detail')?.inert)
  const protectedUnload = await current.page.evaluate(() => { const event = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented })
  assert.equal(protectedUnload, true)
  await current.page.keyboard.press('Escape')
  assert.equal(await dialog.isVisible(), true)
  assert.equal(await dialog.getByRole('button', { name: '关闭', exact: true }).isDisabled(), true)
  current.state.failUpload = true
  release()
  await dialog.getByRole('alert').getByText('隔离测试：上传失败，请重试', { exact: true }).waitFor()
  assert.equal(await dialog.locator('.solution-word-list li').count(), 2)
  current.state.delayUpload = null
  current.state.failUpload = false
  current.state.failPreview = true
  await dialog.locator('.solution-word-actions').getByRole('button', { name: '预览 方案说明.docx', exact: true }).click()
  const failedPreview = current.page.getByRole('dialog', { name: 'Word 预览 · 方案说明.docx', exact: true })
  await failedPreview.getByText('预览暂不可用', { exact: true }).waitFor()
  current.state.failPreview = false
  await failedPreview.getByRole('button', { name: '重试预览', exact: true }).click()
  await failedPreview.locator('canvas').waitFor()
  await failedPreview.getByRole('button', { name: '关闭预览', exact: true }).click()
  await dialog.getByRole('button', { name: '移除 旧版方案.doc', exact: true }).click()
  let confirmation = current.page.getByRole('dialog', { name: '移除方案申报书', exact: true })
  await confirmation.getByRole('button', { name: '取消', exact: true }).click()
  assert.equal(await dialog.locator('.solution-word-list li').count(), 2)
  current.state.failSave = true
  await dialog.getByRole('button', { name: '移除 旧版方案.doc', exact: true }).click()
  confirmation = current.page.getByRole('dialog', { name: '移除方案申报书', exact: true })
  await confirmation.getByRole('button', { name: '移除', exact: true }).click()
  await current.page.getByText('草稿已在其他页面更新，本页修改已保留，请重新读取后核对', { exact: true }).waitFor()
  assert.equal(await dialog.locator('.solution-word-list li').count(), 1, 'local changes survive save conflicts')
  assert.equal(await dialog.getByRole('button', { name: '上传方案申报书', exact: true }).count(), 0)
  await current.context.close()
  results.push({ name: 'validation-busy-failure-retry-remove-conflict', status: 'passed' })

  for (const readCase of info.cases.filter(value => value.scope === 'company' || !value.scope)) {
    current = await open(readCase, { reader: true, viewport: readCase.project ? viewports[0] : viewports[3] })
    if (readCase.project) await selectRoom(current.page)
    for (const label of documentLabels) {
      dialog = await attachments(current, label)
      assert.equal(await dialog.getByRole('button', { name: `上传${label}`, exact: true }).count(), 0)
      assert.equal(await dialog.getByRole('button', { name: /^移除 / }).count(), 0)
      await preview(current, dialog, '方案说明.docx')
      await closeList(dialog)
    }
    assert.deepEqual(current.errors, [])
    await current.context.close()
  }
  results.push({ name: 'readonly-template-and-solution-desktop-mobile', status: 'passed' })

  current = await open(info.cases.find(value => value.key === 'personal-product'))
  dialog = await attachments(current, '建设方案')
  await dialog.getByRole('button', { name: '移除 旧版方案.doc', exact: true }).click()
  await current.page.getByRole('dialog', { name: '移除建设方案', exact: true }).getByRole('button', { name: '移除', exact: true }).click()
  await waitSaved(current.page)
  await closeList(dialog)
  dialog = await attachments(current)
  assert.equal(await dialog.locator('.solution-word-list li').count(), 2)
  await closeList(dialog)
  await current.page.reload()
  await waitSaved(current.page)
  dialog = await attachments(current, '建设方案')
  assert.equal(await dialog.locator('.solution-word-list li').count(), 1, 'removal survives refresh without touching the application list')
  await closeList(dialog)
  results.push({ name: 'remove-construction-preserves-application-after-refresh', status: 'passed' })
  current.state.legacyBackend = true
  for (const label of documentLabels) {
    const dialog = await attachments(current, label)
    await dialog.getByText('附件分类上传待发布后启用，已有文档可预览、下载和移除。', { exact: true }).waitFor()
    assert.equal(await current.page.getByText('请求方法不受支持', { exact: true }).count(), 0, 'expected legacy capability response must not show an error toast')
    assert.equal(await dialog.locator('input[type=file]').count(), 0)
    assert.equal(await dialog.locator('.solution-word-list li').count(), label === '建设方案' ? 1 : 2)
    await closeList(dialog)
  }
  await current.context.close()
  results.push({ name: 'preview-with-previous-backend-prevents-misclassified-uploads', status: 'passed' })

  current = await open(info.cases.find(value => value.key === 'company-project'), { legacyTemplate: true })
  await current.page.getByText('公司模板附件共享尚未发布，当前仅可查看。', { exact: true }).waitFor()
  assert.equal(await current.page.getByRole('button', { name: /^保存模板/ }).isDisabled(), true)
  dialog = await attachments(current)
  assert.equal(await dialog.locator('.solution-word-list li').count(), 2)
  assert.equal(await dialog.locator('input[type=file]').count(), 0)
  assert.equal(await dialog.getByRole('button', { name: /^移除 / }).count(), 0)
  await closeList(dialog)
  assert.equal(current.state.writes, 0, 'old company-template APIs must never receive a write with the new contract')
  await current.page.screenshot({ path: join(output, 'legacy-company-template-readonly.png') })
  await current.context.close()
  results.push({ name: 'old-backend-company-template-readonly-with-merged-files', status: 'passed' })

  const empty = await api('/solution-templates', { method: 'POST', data: { scope: 'company', business_type: 'project', name: '无教室共享附件验收' } })
  const emptyCase = { key: 'empty-company-project', scope: 'company', project: true, singleClassroom: true,
    id: empty.id, endpoint: `/solution-templates/${empty.id}`, path: `/solution-templates/${empty.id}/edit?tab=company` }
  current = await open(emptyCase)
  dialog = await attachments(current)
  await dialog.locator('input[type=file]').setInputFiles(join(info.files, '方案说明.docx'))
  await dialog.locator('.solution-word-list li').waitFor()
  await waitSaved(current.page)
  await closeList(dialog)
  await exerciseDesignDocuments(current)
  await current.page.getByRole('button', { name: /^保存模板/ }).click()
  await current.page.getByText('模板已保存', { exact: true }).waitFor()
  const emptySaved = await api(emptyCase.endpoint)
  assert.equal(emptySaved.payload.templateWordAttachments.length, 1)
  assert.equal(emptySaved.payload.extraClassrooms.length, 0)
  assert.equal(emptySaved.payload.items.length, 0)
  assert.equal(Object.values(emptySaved.payload.templateDesignDocuments).flat().length, 4)
  await current.context.close()
  results.push({ name: 'company-without-classrooms-can-upload-and-save-six-types', status: 'passed' })

} catch (error) {
  await current?.page.screenshot({ path: join(output, 'failure.png'), fullPage: true }).catch(() => {})
  await writeFile(join(output, 'failure-dom.txt'), await current?.page.locator('body').ariaSnapshot().catch(() => '') || '')
  throw error
} finally {
  await writeFile(join(output, 'results.json'), JSON.stringify(results, null, 2))
  await writeFile(join(output, 'fixture-errors.log'), fixtureErrors)
  await browser.close()
  await vite?.close()
  fixture.kill()
}
console.log(`Passed ${results.length} Word attachment scenarios. Evidence: ${output}`)
