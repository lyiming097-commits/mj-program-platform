import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync, mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

const repository = fileURLToPath(new URL('../', import.meta.url));
const frontend = createRequire(path.join(repository, 'apps/starter-app/frontend/package.json'));
const { chromium } = createRequire(path.join(repository, '.codex-artifacts/package.json'))('playwright');
const { createServer } = await import(frontend.resolve('vite'));
const { default: vue } = await import(frontend.resolve('@vitejs/plugin-vue'));
const { parse } = frontend('@vue/compiler-sfc');
const { parse: parseTemplate } = frontend('@vue/compiler-dom');

// Small real application components run independently of accounts and backend data.
const cases = [
  ['after-sales', 'components/ModalShell.vue', '.as-modal-mask', '.as-modal'],
  ['competitive', 'shared/AppModal.vue', '.modal-layer', '.modal-panel'],
  ['feedback', 'components/feedback/ConfirmDialog.vue', '.fixed.inset-0', '[role="alertdialog"], [role="dialog"]'],
  ['help', 'components/help/ConfirmDialog.vue', '.fixed.inset-0', '[role="alertdialog"], [role="dialog"]'],
  ['reward', 'components/reward/ConfirmDialog.vue', '.fixed.inset-0', '[role="alertdialog"], [role="dialog"]'],
  ['procurement-intelligence', 'components/UnsavedChangesDialog.vue', '.fixed.inset-0', '[role="alertdialog"], [role="dialog"]'],
  ['starter-app', 'components/UnsavedChangesDialog.vue', '.fixed.inset-0', '[role="alertdialog"], [role="dialog"]'],
  ['task-management', 'components/ConfirmDialog.vue', '.confirm-dialog-backdrop', '.confirm-dialog'],
  ['production-order-new', 'components/ui/ModalDialog.vue', '.modal-backdrop', '.modal-dialog'],
  ['dev-management', 'components/product-development/ProductAttachmentPreview.vue', '.attachment-preview-layer', '.attachment-preview-modal'],
];
// These workspaces need backend context. Exercise their checked-in native mask
// binding in isolation, while the full applications are covered by build checks.
const sourceCases = [
  ['auth', 'components/settings/SettingsWorkspace_web.vue', 'closeProxyConfirm'],
  ['cable-mall', 'components/cable-mall/CableMallWorkspace_web.vue', 'project-modal-mask'],
  ['product-archive', 'components/product-archive/ProductArchiveWorkspace_web.vue', "floatingLayerBinding('productBomImport')"],
];

function sourceMaskFixture(app, relativeFile, marker) {
  const filename = path.join(repository, 'apps', app, 'frontend/src', relativeFile);
  const { descriptor } = parse(readFileSync(filename, 'utf8'));
  const ast = parseTemplate(descriptor.template.content);
  let mask;
  function visit(node) {
    if (node.type !== 1) return;
    if (!mask && node.props.some(p => p.name === 'backdrop-dismiss') && node.props.some(p => p.loc.source.includes(marker))) mask = node;
    node.children.forEach(visit);
  }
  ast.children.forEach(visit);
  assert.ok(mask, `${filename}: original backdrop directive missing`);
  const callback = mask.props.find(p => p.name === 'backdrop-dismiss').exp.content;
  assert.match(callback, /^[\w$]+(?:\.[\w$]+)*$/, 'source fixture requires a direct close callback');
  return `<script setup>\nimport { backdropDismiss as vBackdropDismiss } from '@platform-ui/backdrop-dismiss.js';\nconst props=defineProps({ open:Boolean });const emit=defineEmits(['close']);const ${callback}=()=>emit('close');\n</script>\n<template><${mask.tag} v-if="open" data-source-mask ${mask.props.find(p=>p.name==='backdrop-dismiss').loc.source}><section data-source-panel><h2>遮罩回归</h2><button type="button" @click="${callback}">关闭</button></section></${mask.tag}></template>`;
}

await test('各应用桌面遮罩交互回归', async t => {
  const browser = await chromium.launch({ headless: true });
  try {
    for (const [app, file, mask, panel] of [...cases, ...sourceCases.map(([a,f,m])=>[a,f,'[data-source-mask]','[data-source-panel]',m])]) {
      await t.test(`${app}: 内容跨界不退出，遮罩完整点击退出`, async () => {
        const config = sourceCases.find(([a])=>a===app);
        const directory = mkdtempSync(path.join(os.tmpdir(), `app-backdrop-${app}-`));
        const appRoot = path.join(repository,'apps',app,'frontend');
        const appTools = createRequire(path.join(appRoot,'package.json'));
        if(config)writeFileSync(path.join(directory,'SourceMask.vue'),sourceMaskFixture(...config));
        const importPath=config?'./SourceMask.vue':path.join(appRoot,'src',file);
        writeFileSync(path.join(directory,'index.html'),'<div id="app"></div><script type="module" src="/main.js"></script>');
        writeFileSync(path.join(directory,'main.js'),`import {createApp} from 'vue';import App from './App.vue';createApp(App).mount('#app');`);
        writeFileSync(path.join(directory,'App.vue'),`<script setup>import {ref} from 'vue';import Surface from ${JSON.stringify(importPath)};const open=ref(true),closes=ref(0);const close=()=>{closes.value++;open.value=false;};</script><template><output data-testid="closes">{{closes}}</output><Surface v-if="open" :open="open" title="遮罩回归" message="确认关闭" :attachment="{name:'sample.unknown'}" @close="close" @cancel="close"><p>内容区域</p></Surface></template><style>${mask}{position:fixed!important;inset:0!important;display:flex!important;align-items:center!important;justify-content:center!important;background:#0005!important;padding:0!important;z-index:10!important}${panel}{position:relative!important;inset:auto!important;width:500px!important;height:320px!important;max-height:320px!important;margin:0!important;background:white!important;transform:none!important;flex:none!important;overflow:auto!important}body{margin:0}[data-testid=closes]{position:fixed;z-index:20;bottom:0;left:0}</style>`);
        const server = await createServer({configFile:false,root:directory,plugins:[vue()],resolve:{alias:{'@':path.join(appRoot,'src'),'@platform-ui':path.join(repository,'packages/platform-ui/src'),vue:appTools.resolve('vue/dist/vue.runtime.esm-bundler.js'),'@lucide/vue':path.join(path.dirname(frontend.resolve('@lucide/vue/package.json')), 'dist/esm/lucide-vue.mjs'),'lucide-vue-next':path.join(repository, 'apps/competitive/frontend/node_modules/lucide-vue-next/dist/esm/lucide-vue-next.js')}},server:{host:'127.0.0.1',port:0,fs:{allow:[repository,directory]}},optimizeDeps:{noDiscovery:true}});
        const page=await browser.newPage({viewport:{width:1440,height:900}});
        const errors=[];page.on('pageerror',e=>errors.push(e.message));
        try{
          await server.listen();await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/`);
          await page.locator(mask).first().waitFor({timeout:15000}).catch(error=>{throw new Error(error.message+'; page errors: '+errors.join('; '));});
          const count=async()=>Number(await page.getByTestId('closes').textContent());
          const gesture=async(start,end)=>{await page.mouse.move(...start);await page.mouse.down();await page.mouse.move(...end,{steps:4});await page.mouse.up();};
          await gesture([720,450],[30,30]);assert.equal(await count(),0);
          await gesture([30,30],[720,450]);assert.equal(await count(),0);
          await page.mouse.click(720,450);assert.equal(await count(),0);
          await page.mouse.move(30,30);await page.mouse.down();assert.equal(await count(),0);
          await page.mouse.up();assert.equal(await count(),1);
          assert.deepEqual(errors,[]);
        }finally{await page.close();await server.close();rmSync(directory,{recursive:true,force:true});}
      });
    }
  }finally{await browser.close();}
});
