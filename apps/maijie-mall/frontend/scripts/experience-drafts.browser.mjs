import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {createServer} from 'vite';
import {spawn} from 'node:child_process';
import {mkdtemp, mkdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const {chromium} = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const out = (process.env.MALL_TEST_OUTPUT ? resolve(process.env.MALL_TEST_OUTPUT) : await mkdtemp(join(tmpdir(),'mall-experience-'))) + '/';
await mkdir(out,{recursive:true});
const fixture = spawn(process.env.MALL_TEST_PYTHON || 'python3', [fileURLToPath(new URL('./experience-fixture-server.py',import.meta.url))], {
  env:{...process.env,MALL_TEST_OUTPUT:out},stdio:['ignore','pipe','pipe'],
});
let fixtureErrors='';
fixture.stderr.on('data',data=>fixtureErrors+=data);
process.on('exit',()=>fixture.kill());
const info = await new Promise((resolve,reject)=>{
  let buffer='';
  const timer=setTimeout(()=>{fixture.kill();reject(new Error('Fixture startup timed out: '+fixtureErrors));},60000);
  fixture.once('error',error=>{clearTimeout(timer);reject(error)});
  fixture.once('exit',code=>{clearTimeout(timer);reject(new Error('Fixture exited '+code+': '+fixtureErrors))});
  fixture.stdout.on('data',data=>{buffer+=data;const line=buffer.split('\n').slice(0,-1).find(line=>line.startsWith('{'));if(line){clearTimeout(timer);resolve(JSON.parse(line));}});
});
const vite = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({root:fileURLToPath(new URL('../',import.meta.url)),cacheDir:out+'vite-cache',server:{host:'127.0.0.1',port:0,hmr:false,watch:null}});
if(vite)await vite.listen();
const origin=process.env.MALL_FRONTEND_ORIGIN || 'http://127.0.0.1:'+vite.httpServer.address().port;
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined});
console.log('Test artifacts: '+out);
const results=[];let pages=[];
async function api(method,path,data,user='alice'){const r=await fetch(info.origin+'/api/maijie-mall'+path,{method,headers:{'X-Review-User':user,'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});const body=await r.json();assert.equal(r.ok,true,JSON.stringify(body));return body.data;}
const draftPath=`/solutions/${info.solution}/working-draft`;
async function open(options={}){const page=await browser.newPage({viewport:options.viewport || {width:1440,height:960}});pages.push(page);page.setDefaultTimeout(15000);const errors=[],requests=[],state={...options},user=options.user || 'alice';page.on('pageerror',e=>errors.push(e.message));
// The unified preview advertises its gateway HMR port. Keep isolated browser
// checks on the loopback Vite server while all business APIs use the fixture.
if(process.env.MALL_FRONTEND_ORIGIN)await page.addInitScript(origin=>{
  const NativeWebSocket=window.WebSocket;
  window.WebSocket=class extends NativeWebSocket{
    constructor(url,protocols){
      const socket=new URL(url,location.href);
      if(socket.pathname.includes('/__preview/ws/maijie-mall')){
        const target=new URL(origin);socket.host=target.host;socket.protocol=target.protocol==='https:'?'wss:':'ws:';
      }
      super(socket.href,...(protocols===undefined?[]:[protocols]));
    }
  };
},origin);
await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
await page.route('**/api/**',async route=>{const req=route.request(),u=new URL(req.url());if(!u.pathname.startsWith('/api/'))return route.continue();requests.push({path:u.pathname,method:req.method()});
if(u.pathname==='/api/auth/session/validate')return route.fulfill({json:{userId:'review-'+user,name:'隔离测试-'+user,sessionId:'isolated',canUseSystemAdmin:false}});
if(!u.pathname.startsWith('/api/maijie-mall/')||u.pathname.includes('/product-requirements/'))return route.fulfill({json:{success:true,data:{items:[]}}});
if(u.pathname.endsWith('/working-draft')&&((state.failWrites&&req.method()==='PUT')||(state.failReads&&req.method()==='GET')))return route.fulfill({status:503,json:{success:false,message:'隔离故障'}});
if(state.failDelete&&u.pathname===`/api/maijie-mall/solutions/${info.solution}`&&req.method()==='DELETE')return route.fulfill({status:503,json:{success:false,message:'隔离删除失败'}});
const response=await route.fetch({url:info.origin+u.pathname+u.search,headers:{...req.headers(),'X-Review-User':user},timeout:15000});return route.fulfill({response});});
await page.goto(`${origin}/maijie-mall/#${options.path || `/opportunity/${info.opportunity}/solution/${info.solution}`}`);
await page.locator('.solution-detail').waitFor();await page.locator('.working-draft-status').getByText(options.failReads?'工作草稿读取失败，已暂停编辑以保护原有内容，请重新读取':'工作草稿已保存',{exact:true}).waitFor();return {page,errors,requests,state};}
async function quantity(page,value){const input=page.locator('.summary-quantity-column').getByRole('spinbutton').first();await input.fill(String(value));await input.press('Tab');}
async function waitSaved(page){await page.locator('.working-draft-status').getByText('工作草稿已保存',{exact:true}).waitFor();}
async function run(name,fn){if(process.env.ONLY&&!name.includes(process.env.ONLY))return;const previous=await api('GET',draftPath);await api('DELETE',draftPath,{_draft_revision:previous?.revision??'0'});try{await fn();results.push({name,status:'passed'});}catch(e){const page=pages.at(-1);await page?.screenshot({path:out+'failure-'+name+'.png',fullPage:true}).catch(()=>{});await writeFile(out+'failure-'+name+'.txt',await page?.locator('body').ariaSnapshot().catch(()=>''));results.push({name,status:'failed',error:e.stack});}finally{for(const p of pages)await p.close();pages=[];}console.log(JSON.stringify(results.at(-1)));await writeFile(out+'browser-fixed-results'+(process.env.ONLY?'-'+process.env.ONLY:'')+'.json',JSON.stringify(results,null,2));}
try{
await run('template-export-company-personal-product-project', async () => {
  for (const business of ['product', 'project']) {
    for (const scope of ['company', 'personal']) {
      const user = scope === 'company' ? 'admin' : 'alice';
      const template = await api('POST', '/solution-templates', {
        name:`隔离导出-${scope}-${business}`, scope, business_type:business,
      }, user);
      const path = `/solution-templates/${template.id}/working-draft`;
      const initial = await api('GET', path, undefined, user);
      const base = await api('GET', `/solutions/${info.solution}`);
      const model = `EXPORT-${scope}-${business}`;
      await api('PUT', path, {
        ...template.payload,
        items:base.items.map(row => ({...row, quantity:2, classroom_type:business === 'project' ? '导出教室' : '未分组',
          snapshot_json:{...row.snapshot_json, model}})),
        roomCounts:business === 'project' ? {'导出教室':2} : {},
        _draft_revision:initial.revision,
      }, user);
      const x = await open({path:`/solution-templates/${template.id}/edit`, user});
      if (business === 'project') await x.page.locator('.classroom-overview-table').getByText('导出教室', {exact:true}).click();
      await quantity(x.page, 7.5);
      await x.page.getByRole('button', {name:'导出 Excel',exact:true}).click();
      const download = x.page.waitForEvent('download');
      const response = x.page.waitForResponse(r => new URL(r.url()).pathname === `/api/maijie-mall/exports/solution-templates/${template.id}`);
      await x.page.getByRole('dialog', {name:'导出方案 Excel'}).getByRole('button', {name:'导出',exact:true}).click();
      assert.equal((await response).status(), 200);
      await (await download).saveAs(out + `template-${scope}-${business}-7.5.xlsx`);
      await x.page.getByText('方案 Excel 已导出', {exact:true}).waitFor();
      await x.page.getByRole('dialog', {name:'导出方案 Excel'}).waitFor({state:'hidden'});
      const draft = await api('GET', path, undefined, user);
      assert.equal(draft.payload.items[0].quantity, 7.5);
      assert.equal(draft.payload.items[0].snapshot_json.model, model);
      assert.equal((await api('GET', `/solution-templates/${template.id}`, undefined, user)).payload.items.length, 0);
      assert.equal(x.requests.some(r => r.path.startsWith('/api/maijie-mall/exports/solutions/')), false);
      assert.deepEqual(x.errors, []);
      await x.page.locator('.solution-table .el-scrollbar__wrap').evaluateAll(nodes => nodes.forEach(node => {node.scrollLeft = 0}));
      await x.page.screenshot({path:out + `template-${scope}-${business}-exported.png`,fullPage:true});
      await x.page.close();
    }
  }
});
await run('template-export-stale-draft-preserves-local-edit', async () => {
  const template = await api('POST', '/solution-templates', {
    name:'模板并发导出回归', scope:'personal', source_solution_id:info.solution,
  });
  const a = await open({path:`/solution-templates/${template.id}/edit`});
  const b = await open({path:`/solution-templates/${template.id}/edit`});
  await quantity(a.page, 5);
  await waitSaved(a.page);
  await quantity(b.page, 8);
  let downloads = 0;
  b.page.on('download', () => downloads++);
  await b.page.getByRole('button', {name:'导出 Excel',exact:true}).click();
  await b.page.getByRole('dialog', {name:'导出方案 Excel'}).getByRole('button', {name:'导出',exact:true}).click();
  await b.page.locator('.working-draft-status').getByRole('button', {name:'重新读取草稿'}).waitFor();
  assert.equal(downloads, 0);
  assert.equal(b.requests.some(r => r.path.includes('/exports/')), false);
  assert.equal((await api('GET', `/solution-templates/${template.id}/working-draft`)).payload.items[0].quantity, 5);
  assert.equal(Number(await b.page.locator('.summary-quantity-column').getByRole('spinbutton',{includeHidden:true}).first().inputValue()), 8);
  assert.deepEqual([...a.errors, ...b.errors], []);
  await b.page.screenshot({path:out + 'template-real-conflict-preserved.png',fullPage:true});
});
await run('failed-save-close-refresh-export-retry',async()=>{const x=await open({failWrites:true});await quantity(x.page,7);await x.page.getByText('工作草稿未保存，请检查网络后重试',{exact:true}).waitFor();let downloads=0;x.page.on('download',()=>downloads++);await x.page.getByRole('button',{name:'导出 Excel',exact:true}).click();await x.page.getByRole('dialog',{name:'导出方案 Excel'}).getByRole('button',{name:'导出',exact:true}).click();await x.page.waitForTimeout(400);assert.equal(downloads,0);assert.equal(x.requests.filter(r=>r.path.includes('/exports/')).length,0);await x.page.getByRole('dialog',{name:'导出方案 Excel'}).getByRole('button',{name:'取消',exact:true}).click();await x.page.locator('.module-route-drawer').getByRole('button',{name:'关闭',exact:true}).click();await x.page.getByRole('button',{name:'继续编辑',exact:true}).click();assert.ok(x.page.url().includes('/solution/'));assert.equal(await api('GET',draftPath),null);const protectedUnload=await x.page.evaluate(()=>{const e=new Event('beforeunload',{cancelable:true});window.dispatchEvent(e);return e.defaultPrevented});assert.equal(protectedUnload,true);x.state.failWrites=false;await x.page.getByRole('button',{name:'重试保存',exact:true}).click();await waitSaved(x.page);assert.equal((await api('GET',draftPath)).payload.items[0].quantity,7);await x.page.getByRole('button',{name:'导出 Excel',exact:true}).click();const download=x.page.waitForEvent('download');await x.page.getByRole('dialog',{name:'导出方案 Excel'}).getByRole('button',{name:'导出',exact:true}).click();await (await download).saveAs(out+'fixed-export-7.xlsx');await x.page.locator('.module-route-drawer').getByRole('button',{name:'关闭',exact:true}).click();await x.page.waitForFunction(()=>!document.querySelector('.solution-detail'));assert.deepEqual(x.errors,[]);});
await run('failed-read-preserves-existing-draft',async()=>{const base=await api('GET','/solutions/'+info.solution);await api('PUT',draftPath,{name:'先前草稿',items:base.items.map(r=>({...r,quantity:9})),_draft_revision:'0'});const x=await open({failReads:true});assert.equal(await x.page.locator('.solution-detail-workspace').getAttribute('inert'),'');assert.equal((await api('GET',draftPath)).payload.items[0].quantity,9);x.state.failReads=false;await x.page.getByRole('button',{name:'重新读取草稿',exact:true}).click();await waitSaved(x.page);assert.equal(Number(await x.page.locator('.summary-quantity-column').getByRole('spinbutton').first().inputValue()),9);assert.deepEqual(x.errors,[]);});
await run('same-user-stale-tab-conflict',async()=>{const a=await open(),b=await open();await quantity(a.page,5);await waitSaved(a.page);await b.page.getByRole('button',{name:'编辑方案信息',exact:true}).click();const dialog=b.page.getByRole('dialog').filter({has:b.page.getByText('方案名称',{exact:true})});await dialog.getByRole('textbox').first().fill('旧页修改名称');await dialog.getByRole('button',{name:/保存|确定/}).click();await b.page.getByText('草稿已在其他页面更新，本页修改已保留，请重新读取后核对',{exact:true}).waitFor();assert.equal((await api('GET',draftPath)).payload.items[0].quantity,5);await b.page.getByRole('button',{name:'重新读取草稿',exact:true}).click();await b.page.getByRole('button',{name:'放弃退出',exact:true}).click();await waitSaved(b.page);assert.equal(Number(await b.page.locator('.summary-quantity-column').getByRole('spinbutton').first().inputValue()),5);assert.deepEqual([...a.errors,...b.errors],[]);});
await run('delete-failure-retains-edit-and-can-retry',async()=>{const x=await open({failWrites:true,failDelete:true});await quantity(x.page,6);await x.page.getByText('工作草稿未保存，请检查网络后重试',{exact:true}).waitFor();await x.page.getByRole('button',{name:'删除',exact:true}).click();await x.page.locator('.el-popconfirm').getByRole('button',{name:/是|确定/}).click();await x.page.waitForTimeout(300);assert.equal(await x.page.locator('.dirty-dot').count(),1);x.state.failWrites=false;await x.page.getByRole('button',{name:'重试保存',exact:true}).click();await waitSaved(x.page);assert.equal((await api('GET',draftPath)).payload.items[0].quantity,6);assert.deepEqual(x.errors,[]);});
await run('stale-export-offers-persistent-reload', async () => {
  const x = await open();
  const other = await open();
  await quantity(other.page, 5);
  await waitSaved(other.page);
  let downloads = 0;
  x.page.on('download', () => downloads++);
  await x.page.getByRole('button', {name:'导出 Excel',exact:true}).click();
  await x.page.getByRole('dialog', {name:'导出方案 Excel'}).getByRole('button', {name:'导出',exact:true}).click();
  await x.page.locator('.working-draft-status').getByRole('button',{name:'重新读取草稿'}).waitFor();
  assert.equal(downloads, 0);
  assert.equal((await api('GET',draftPath)).payload.items[0].quantity, 5);
  assert.deepEqual(x.errors, []);
});
await run('template-save-followed-by-failed-read-stays-locked', async () => {
  const template = await api('POST', '/solution-templates', {name:'模板回归',scope:'personal',source_solution_id:info.solution});
  const x = await open({path:`/solution-templates/${template.id}/edit`});
  await quantity(x.page, 4);
  await waitSaved(x.page);
  x.state.failReads = true;
  await x.page.getByRole('button', {name:'保存模板',exact:true}).click();
  await x.page.getByText('工作草稿读取失败，已暂停编辑以保护原有内容，请重新读取',{exact:true}).waitFor();
  const input = x.page.locator('.summary-quantity-column').getByRole('spinbutton',{includeHidden:true}).first();
  assert.equal(await input.evaluate(el=>Boolean(el.closest('[inert]'))), true);
  assert.equal((await api('GET',`/solution-templates/${template.id}`)).payload.items[0].quantity, 4);
  x.state.failReads = false;
  await x.page.getByRole('button',{name:'重新读取草稿',exact:true}).click();
  await waitSaved(x.page);
  assert.equal(Number(await input.inputValue()), 4);
  assert.deepEqual(x.errors, []);
});
await run('sync-version-confirmation-and-stale-delete', async () => {
  const x = await open();
  await quantity(x.page, 5);
  await waitSaved(x.page);
  await x.page.getByText('版本记录', {exact:true}).click();
  await x.page.getByRole('button', {name:'同步版本',exact:true}).first().click();
  await x.page.getByRole('button', {name:'继续编辑',exact:true}).click();
  assert.equal((await api('GET', draftPath)).payload.items[0].quantity, 5);
  await x.page.getByRole('button', {name:'同步版本',exact:true}).first().click();
  const draft = await api('GET', draftPath);
  draft.payload.items[0].quantity = 9;
  await api('PUT', draftPath, {...draft.payload,_draft_revision:draft.revision});
  await x.page.getByRole('button', {name:'放弃退出',exact:true}).click();
  await x.page.getByText('同步失败，本页修改已保留，请重新读取后重试',{exact:true}).waitFor();
  assert.equal((await api('GET', draftPath)).payload.items[0].quantity, 9);
  assert.deepEqual(x.errors, []);
});
await run('fractional-cart-version-export',async()=>{const x=await open();await x.page.getByRole('button',{name:'添加产品',exact:true}).click();await x.page.getByRole('radio',{name:'购物车',exact:true}).locator('..').click();await x.page.locator('.cart-picker-short-name').getByText('标准设备',{exact:true}).waitFor();await x.page.getByRole('button',{name:/确认添加.*产品清单/}).click();await waitSaved(x.page);assert.equal((await api('GET',draftPath)).payload.items[0].quantity,1.5);await x.page.getByRole('button',{name:'保存为新版本',exact:true}).click();const prompt=x.page.getByRole('dialog').filter({has:x.page.getByText('保存新版本',{exact:true})});await prompt.getByRole('textbox').fill('小数数量回归');const saved=x.page.waitForResponse(r=>r.url().endsWith('/versions')&&r.request().method()==='POST');await prompt.getByRole('button',{name:'生成版本',exact:true}).click();const response=await (await saved).json();assert.equal(response.data.items[0].quantity,1.5);await x.page.getByRole('button',{name:'导出 Excel',exact:true}).click();const download=x.page.waitForEvent('download');await x.page.getByRole('dialog',{name:'导出方案 Excel'}).getByRole('button',{name:'导出',exact:true}).click();await (await download).saveAs(out+'fixed-fractional-1.5.xlsx');assert.deepEqual(x.errors,[]);});
}finally{await browser.close();await vite?.close();fixture.kill();}
assert.ok(results.every(r=>r.status==='passed'),JSON.stringify(results));
