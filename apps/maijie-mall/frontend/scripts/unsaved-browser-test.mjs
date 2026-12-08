import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__unsaved-regression.js'
const fixture = `
import { createApp, h, ref } from 'vue';
import ElementPlus, { ElButton, ElDialog, ElInput, ElMessageBox } from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import { confirmDiscardChanges, createUnsavedPromptBeforeClose } from '/src/utils/unsavedChanges.js';

createApp({
  setup() {
    const dialogVisible = ref(true);
    const draft = ref('');
    const guardDialogClose = async done => {
      if (!draft.value || await confirmDiscardChanges()) done();
    };
    const requestDialogClose = () => guardDialogClose(() => { dialogVisible.value = false; });
    const openPrompt = () => ElMessageBox.prompt('填写后取消应触发提醒', '输入型小窗口', {
      confirmButtonText: '提交',
      cancelButtonText: '取消',
      beforeClose: createUnsavedPromptBeforeClose(),
    }).catch(() => {});

    return () => h('main', [
      h('button', { type: 'button', onClick: () => { dialogVisible.value = true; } }, '打开嵌套编辑'),
      h('button', { type: 'button', onClick: openPrompt }, '打开输入窗口'),
      h(ElDialog, {
        modelValue: dialogVisible.value,
        title: '嵌套编辑',
        width: '520px',
        zIndex: 3300,
        beforeClose: guardDialogClose,
        'onUpdate:modelValue': value => { dialogVisible.value = value; },
      }, {
        default: () => h(ElInput, {
          modelValue: draft.value,
          placeholder: '填写测试内容',
          'aria-label': '测试内容',
          'onUpdate:modelValue': value => { draft.value = value; },
        }),
        footer: () => h(ElButton, { onClick: requestDialogClose }, () => '取消编辑'),
      }),
    ]);
  },
}).use(ElementPlus).mount('#app');
`

const server = await createServer({
  root,
  base: '/',
  server: { host: '127.0.0.1', port: 0 },
  plugins: [{
    name: 'unsaved-regression-fixture',
    resolveId(id) { if (id === fixtureId) return id },
    load(id) { if (id === fixtureId) return fixture },
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__unsaved-regression') return next()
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
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__unsaved-regression`)

  const editDialog = page.getByRole('dialog', { name: '嵌套编辑', exact: true })
  await editDialog.getByRole('textbox', { name: '测试内容' }).fill('未保存内容')
  await editDialog.getByRole('button', { name: '取消编辑' }).click()

  const warning = page.getByRole('dialog', { name: '放弃未提交内容？', exact: true })
  await warning.waitFor({ state: 'visible' })
  const overlayZIndex = Number(await page.locator('.unsaved-changes-message-box-modal').evaluate(node => getComputedStyle(node).zIndex))
  const boxZIndex = Number(await page.locator('.unsaved-changes-message-box').evaluate(node => getComputedStyle(node).zIndex))
  assert.equal(overlayZIndex, 5000, '提醒遮罩必须高于所有业务弹层')
  assert.equal(boxZIndex, 5001, '提醒窗口必须高于提醒遮罩')

  await warning.getByRole('button', { name: '继续编辑' }).click()
  await warning.waitFor({ state: 'hidden' })
  assert.equal(await editDialog.isVisible(), true, '继续编辑后原窗口应保持打开')
  assert.equal(await editDialog.getByRole('textbox', { name: '测试内容' }).inputValue(), '未保存内容')

  await editDialog.getByRole('button', { name: '取消编辑' }).click()
  await warning.getByRole('button', { name: '放弃退出' }).click()
  await editDialog.waitFor({ state: 'hidden' })

  await page.getByRole('button', { name: '打开输入窗口' }).click()
  const prompt = page.getByRole('dialog', { name: '输入型小窗口', exact: true })
  await prompt.getByRole('textbox').fill('尚未提交')
  await prompt.getByRole('button', { name: '取消' }).click()
  await warning.waitFor({ state: 'visible' })
  await warning.getByRole('button', { name: '继续编辑' }).click()
  assert.equal(await prompt.isVisible(), true, '继续编辑后输入窗口应保持打开')
  assert.equal(await prompt.getByRole('textbox').inputValue(), '尚未提交')

  await prompt.getByRole('button', { name: '取消' }).click()
  await warning.getByRole('button', { name: '放弃退出' }).click()
  await prompt.waitFor({ state: 'hidden' })
  assert.deepEqual(errors, [])
  console.log('未保存提醒层级、继续编辑和放弃退出行为通过。')
} finally {
  await browser?.close()
  await server.close()
}
