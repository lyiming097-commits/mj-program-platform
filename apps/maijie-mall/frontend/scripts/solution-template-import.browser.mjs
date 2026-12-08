import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__solution-template-import.js'
const fixture = `
import { createApp, h } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createMemoryHistory, RouterView } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import SolutionTemplates from '/src/pages/SolutionTemplates.vue';
import { useAuthStore } from '/src/stores/auth.js';
import api from '/src/api/index.js';

api.get = async (path, options) => ({ data: path === '/solution-template-categories'
  ? [{ id: options?.params?.scope === 'company' ? 1 : 2, name: '未分类', scope: options?.params?.scope }]
  : [] });
api.post = async (path, body) => {
  if (path !== '/solution-templates/import' || body.get('business_type') !== 'product'
    || body.get('scope') !== 'company' || body.get('name') !== '测试模板'
    || body.get('category_id') !== '1'
    || body.get('file')?.name !== 'test.xlsx') throw Error('请求内容不正确');
  if (!window.__retryCreate) throw Object.assign(Error('Excel 格式不正确'), { response: { data: { message: 'Excel 格式不正确' } } });
  return { data: { id: 7, import_stats: { name_matched_count: 2, model_matched_count: 1, temp_reused_count: 1, temp_created_count: 3 } } };
};
const router = createRouter({ history: createMemoryHistory(), routes: [
  { path: '/solution-templates', component: SolutionTemplates },
  { path: '/solution-templates/:templateId/edit', component: { render: () => h('p', '进入模板编辑') } },
] });
const pinia = createPinia();
const store = useAuthStore(pinia);
store.user = {
  can_use_system_admin: window.__testRole === 'system_admin',
  roles: window.__testRole === 'system_admin' ? ['admin'] : [window.__testRole],
};
router.push('/solution-templates?tab=company');
await router.isReady();
createApp({ render: () => h(RouterView) }).use(ElementPlus).use(pinia).use(router).mount('#app');
`
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-template-import-'))
const server = await createServer({
  root,
  cacheDir,
  base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'solution-template-import-fixture',
    resolveId(id) { if (id === fixtureId) return id },
    load(id) { if (id === fixtureId) return fixture },
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__solution-template-import') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  for (const [width, role] of [[1440, 'system_admin'], [1280, 'project_manager'], [1024, 'project_manager'], [390, 'project_manager']]) {
    const page = await browser.newPage({ viewport: { width, height: 844 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.addInitScript(testRole => { window.__testRole = testRole }, role)
    await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__solution-template-import`)
    const downloadedTypes = []
    await page.route('**/api/maijie-mall/solutions/import-template?*', async route => {
      downloadedTypes.push(new URL(route.request().url()).searchParams.get('business_type'))
      await route.fulfill({ status: 200, contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', body: 'template' })
    })
    try { await page.locator('[data-ai-action="solution-template.create.open"]').click() }
    catch (error) { console.log({ width, role, errors, text: await page.locator('body').innerText() }); throw error }
    const dialog = page.getByRole('dialog', { name: '新建公司模板' })
    await dialog.getByText('从 Excel 导入', { exact: true }).click()
    assert.equal(await dialog.getByRole('button', { name: '下载模板' }).count(), 0, '选择业务类型后才显示下载入口')
    await dialog.getByRole('textbox', { name: '模板名称' }).fill('测试模板')
    await dialog.getByRole('button', { name: '创建并导入' }).click()
    await dialog.getByText('请选择业务类型').waitFor()
    await dialog.getByText('产品销售', { exact: true }).click()
    await dialog.getByText('产品销售：产品清单').waitFor()
    if (width >= 768) {
      await dialog.getByText('先按产品名称匹配，未命中再按型号匹配；同名多项用型号区分。', { exact: false }).waitFor()
    } else {
      await dialog.getByText('未命中自动创建临时产品，保留 Excel 资料和报价。', { exact: false }).waitFor()
    }
    if (process.env.SCREENSHOT_DIR && width === 1440) {
      await mkdir(process.env.SCREENSHOT_DIR, { recursive: true })
      await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, 'template-create-import-1440.png'), fullPage: true })
    }
    await dialog.getByRole('button', { name: '下载模板' }).click()
    await page.waitForFunction(() => document.querySelector('.el-message--success')?.textContent?.includes('Excel 模板已下载'))
    await dialog.getByText('项目销售', { exact: true }).click()
    await dialog.getByText('项目销售：每个教室一个工作表').waitFor()
    await dialog.getByRole('button', { name: '下载模板' }).click()
    await page.waitForFunction(() => document.querySelectorAll('.el-message--success').length >= 2)
    assert.deepEqual(downloadedTypes, ['product', 'project'])
    await dialog.getByText('产品销售', { exact: true }).click()
    assert.ok(await dialog.evaluate(node => node.getBoundingClientRect().right <= window.innerWidth + 1), '新建弹窗不应超出视口')
    await dialog.getByRole('button', { name: '创建并导入' }).click()
    await dialog.getByText('请选择要导入的 Excel 文件').waitFor()
    await dialog.locator('input[type="file"]').setInputFiles({ name: 'test.xlsx', mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', buffer: Buffer.from('fixture') })
    await dialog.getByRole('button', { name: '取消' }).click()
    const warning = page.getByRole('dialog', { name: '放弃未提交内容？' })
    await warning.waitFor({ state: 'visible' })
    await warning.getByRole('button', { name: '继续编辑' }).click()
    assert.equal(await dialog.getByRole('textbox', { name: '模板名称' }).inputValue(), '测试模板')
    assert.ok(await dialog.getByText('test.xlsx').isVisible())
    await dialog.getByRole('button', { name: '创建并导入' }).click()
    await dialog.getByRole('alert').getByText('Excel 格式不正确').waitFor()
    assert.ok(await dialog.getByText('test.xlsx').isVisible(), '导入失败后仍保留文件')
    await page.evaluate(() => { window.__retryCreate = true })
    await dialog.getByRole('button', { name: '创建并导入' }).click()
    await page.getByText('进入模板编辑').waitFor()
    if (width >= 768) {
      await page.getByText('模板已创建并导入 Excel，名称匹配 2 项，型号匹配 1 项，复用临时产品 1 项，新增临时产品 3 个', { exact: true }).waitFor()
    } else {
      await page.getByText('模板已创建并导入 Excel', { exact: true }).waitFor()
    }
    assert.deepEqual(errors, [], `页面运行错误：${errors.join('; ')}`)
    await page.close()
  }
  const nonManagerPage = await browser.newPage({ viewport: { width: 390, height: 844 } })
  await nonManagerPage.addInitScript(() => { window.__testRole = 'product_manager' })
  await nonManagerPage.goto(`http://127.0.0.1:${server.httpServer.address().port}/__solution-template-import`)
  assert.equal(await nonManagerPage.locator('[data-ai-action="solution-template.create.open"]').count(), 0, '商品管理员不能新建公司模板')
  await nonManagerPage.getByRole('button', { name: '我的模板', exact: true }).click()
  await nonManagerPage.locator('[data-ai-action="solution-template.create.open"]').waitFor()
  await nonManagerPage.close()
  console.log('新建模板：系统管理员/项目管理员公司模板、商品管理员受限；1440/1280/1024/390 Excel 导入流程通过。')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
