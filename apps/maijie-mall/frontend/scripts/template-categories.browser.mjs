import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__template-categories.js'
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
const role = window.__role || 'system-admin';
const admin = ['system-admin', 'admin', 'project_manager'].includes(role);
let nextId = 4;
const categories = [
 {id:1,name:'多媒体教室',scope:'company',can_edit:admin},
 {id:3,name:'录播教室',scope:'company',can_edit:admin},
 {id:2,name:'个人分类',scope:'personal',can_edit:true},
];
const templates = [
 {id:7,name:'混合式教室方案',scope:'company',business_type:'project',business_type_label:'项目销售',
 category_id:1,category_name:'多媒体教室',usage_scenarios:'常规教室，面积80平方米左右\\n线上、线下学生同上一节课',
 main_equipment:'智慧教学一体机\\n回显大屏\\n无线领夹麦',item_count:3,classroom_count:1,total_budget_price:123456.78,can_edit:admin},
 {id:8,name:'个人产品模板',scope:'personal',business_type:'product',business_type_label:'产品销售',
 category_id:2,category_name:'个人分类',item_count:1,can_edit:true},
 {id:9,name:'个人教室模板',scope:'personal',business_type:'project',business_type_label:'项目销售',
 category_id:2,category_name:'个人分类',usage_scenarios:'个人场景',main_equipment:'个人设备',item_count:2,can_edit:true},
 {id:10,name:'公司产品模板',scope:'company',business_type:'product',business_type_label:'产品销售',
 category_id:3,category_name:'录播教室',item_count:2,can_edit:admin},
];
if(window.__moveFixture){
 categories.push({id:4,name:'空分类',scope:'company',can_edit:admin});
 for(const [id,name,business_type] of [[11,'模板甲','project'],[12,'模板乙','product'],[13,'模板丙','project']])
  templates.push({id,name,business_type,scope:'company',category_id:1,category_name:'多媒体教室',
   business_type_label:business_type==='project'?'项目销售':'产品销售',can_edit:admin,item_count:2,classroom_count:1});
}
if(window.__variantFixture){
 templates.push({...templates[0],id:11,name:'单班教室版本2',total_budget_price:135790.12,main_equipment:'智慧教学一体机\\n回显大屏 2\\n无线领夹麦'});
 if(window.__variantLongFixture)templates.find(item=>item.id===11).main_equipment='智慧教学一体机\\n超高清回显大屏（支持多种信号接入、远程控制与课堂互动显示）\\n无线领夹麦\\n教师摄像机';
 if(window.__variantGrouped)for(const row of templates.filter(item=>[7,11].includes(item.id))){row.variant_group_id='group-test';row.variant_group_name='合并后的单班教室';}
}
window.__requests=[];
window.__sourceRequests=0;
api.get=async(path,options)=>{
 if(path==='/solution-templates/sources'){
  window.__sourceRequests++;
  if(window.__sourceFailure)throw Object.assign(Error('加载失败'),{response:{data:{message:'来源方案暂时不可用，请重试。'}}});
  return {data:[
   {id:101,name:'已保存产品方案',opportunity_name:'产品销售项目',customer_name:'学校甲',business_type:'product',business_type_label:'产品销售',version_no:2,item_count:3},
   {id:102,name:'已保存教室方案',opportunity_name:'项目销售项目',customer_name:'学校乙',business_type:'project',business_type_label:'项目销售',version_no:1,item_count:8},
  ]};
 }
 return {data:structuredClone((path==='/solution-template-categories'?categories:templates)
  .filter(item=>item.scope===options?.params?.scope))};
};
api.post=async(path,payload)=>{
 window.__requests.push({path,payload:structuredClone(payload)});
 if(path.endsWith('/merge')){
  if(window.__mergeFailure)throw Object.assign(Error('合并失败'),{response:{data:{message:'模板位置或合并版本已变化，请刷新后重试'}}});
  const source=templates.find(item=>item.id===Number(path.split('/')[2]));
  const target=templates.find(item=>item.id===payload.target_template_id);
  const sourceGroup=source.variant_group_id,targetGroup=target.variant_group_id;
  for(const row of templates.filter(item=>item.id===source.id||item.id===target.id||(sourceGroup&&item.variant_group_id===sourceGroup)||(targetGroup&&item.variant_group_id===targetGroup))){
   row.variant_group_id=targetGroup||'group-test';row.variant_group_name=payload.group_name;row.category_id=target.category_id;row.category_name=target.category_name;
  }
  return {data:{variant_group_id:target.variant_group_id}};
 }
 if(path.endsWith('/ungroup')){
  const row=templates.find(item=>item.id===Number(path.split('/')[2]));
  const members=templates.filter(item=>item.variant_group_id===row.variant_group_id);
  row.variant_group_id=null;row.variant_group_name='';
  if(members.length===2)for(const member of members){member.variant_group_id=null;member.variant_group_name='';}
  return {data:null};
 }
 if(path.endsWith('/move')){
  if(window.__movePending)await new Promise(resolve=>{window.__resolveMove=resolve});
  if(window.__moveFailure)throw Object.assign(Error('移动失败'),{response:{data:{message:'目标模板已被移动或删除，请刷新后重试'}}});
  const row=templates.find(item=>item.id===Number(path.split('/')[2]));
  const siblings=templates.filter(item=>item.scope===row.scope&&item.category_id===payload.category_id&&item!==row);
  let index=siblings.length;
  if(payload.placement!=='end')index=siblings.findIndex(item=>item.id===payload.anchor_template_id)+(payload.placement==='after'?1:0);
  row.category_id=payload.category_id;row.category_name=categories.find(item=>item.id===payload.category_id).name;
  siblings.splice(index,0,row);
  const others=templates.filter(item=>item.category_id!==payload.category_id);
  templates.splice(0,templates.length,...others,...siblings);
  return {data:{template:structuredClone(row),category_id:payload.category_id,ordered_ids:siblings.map(item=>item.id)}};
 }
 if(path==='/solution-template-categories'){
  const category={id:nextId++,...payload,can_edit:true};categories.push(category);return {data:category};
 }
 if(path==='/solution-templates'){
  if(window.__createFailure)throw Object.assign(Error('创建失败'),{response:{data:{message:'来源模板已删除，请重新选择。'}}});
  const template={id:20,...payload,can_edit:true};templates.push(template);return {data:template};
 }
 throw Error('Unexpected POST '+path);
};
api.put=async(path,payload)=>{
 window.__requests.push({path,payload:structuredClone(payload)});
 const id=Number(path.split('/')[2]);
 const item=path.startsWith('/solution-template-categories/')?categories.find(row=>row.id===id):templates.find(row=>row.id===id);
 Object.assign(item,payload);
 if(path.endsWith('/preview'))item.category_name=categories.find(row=>row.id===item.category_id)?.name;
 return {data:structuredClone(item)};
};
api.delete=async(path)=>{
 window.__requests.push({path});
 const id=Number(path.split('/')[2]);
 const collection=path.startsWith('/solution-template-categories/')?categories:templates;
 collection.splice(collection.findIndex(row=>row.id===id),1);
 return {data:null};
};
const router=createRouter({history:createMemoryHistory(),routes:[
 {path:'/solution-templates',component:SolutionTemplates},
 {path:'/solution-templates/:templateId/edit',component:{render:()=>h('p','进入模板编辑')}},
 {path:'/other',component:{render:()=>h('p','离开模板页')}},
]});
const pinia=createPinia();
useAuthStore(pinia).user={can_use_system_admin:role==='system-admin',roles:[role==='system-admin'?'admin':role],permissions:['solution.edit']};
await router.push('/solution-templates');await router.isReady();
window.__router=router;
createApp({render:()=>h(RouterView)}).use(ElementPlus).use(pinia).use(router).mount('#app');
`
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-template-categories-'))
const server = await createServer({
  root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'template-categories-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__template-categories') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<div id="app" style="padding:16px"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__template-categories`
  if (!process.argv.includes('--variants-only')) {
  for (const width of [1440, 1024]) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.goto(url)
    const templateRow = page.locator('.template-row').filter({ hasText: '混合式教室方案' })
    try { await templateRow.waitFor() } catch (error) {
      console.error('模板页加载失败', { errors, content: await page.locator('body').innerText() })
      throw error
    }
    assert.equal(await page.getByRole('button', { name: '公司模板', exact: true }).getAttribute('aria-current'), 'page')
    const group = page.locator('.category-row').filter({ hasText: '多媒体教室' })
    await group.getByRole('button', { name: '多媒体教室', exact: true }).click()
    assert.equal(await templateRow.isVisible(), false)
    await group.getByRole('button', { name: '多媒体教室', exact: true }).click()
    await templateRow.hover()
    const preview = page.getByRole('article', { name: '模板简介' })
    await preview.waitFor({ state: 'visible' })
    await preview.hover()
    await preview.getByText('智慧教学一体机', { exact: true }).waitFor()
    if (width === 1440) {
      await mkdir('/tmp/mall-template-categories', { recursive: true })
      await page.screenshot({ path: '/tmp/mall-template-categories/preview.png', animations: 'disabled' })
    }
    await preview.getByRole('button', { name: '编辑简介', exact: true }).click()
    const drawer = page.getByRole('dialog', { name: '编辑模板简介' })
    await drawer.getByRole('textbox', { name: '适用场景' }).fill('精品课程录制')
    await drawer.getByRole('textbox', { name: '主要设备' }).fill('高清摄像机\n录播主机')
    assert.equal(await page.evaluate(() => {
      const event = new Event('beforeunload', { cancelable: true });window.dispatchEvent(event);return event.defaultPrevented
    }), true)
    await drawer.getByRole('button', { name: '取消', exact: true }).click()
    const warning = page.getByRole('dialog', { name: '是否放弃修改' })
    await warning.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await drawer.getByRole('textbox', { name: '适用场景' }).inputValue(), '精品课程录制')
    await drawer.getByRole('button', { name: '保存简介', exact: true }).click()
    await drawer.waitFor({ state: 'hidden' })
    const request = await page.evaluate(() => window.__requests.at(-1))
    assert.deepEqual(request, { path: '/solution-templates/7/preview', payload: {
      category_id: 1, usage_scenarios: '精品课程录制', main_equipment: '高清摄像机\n录播主机',
    } })
    await templateRow.hover()
    await preview.getByText('精品课程录制', { exact: true }).waitFor()
    await page.keyboard.press('Escape')
    await preview.waitFor({ state: 'hidden' })
    const search = page.getByRole('searchbox', { name: '搜索分类、模板名称' })
    await search.fill('不存在')
    await page.getByText('没有匹配的分类或模板', { exact: true }).waitFor()
    await search.fill('')
    await page.getByRole('button', { name: '新建分类', exact: true }).click()
    const categoryDialog = page.getByRole('dialog', { name: '新建模板分类' })
    await categoryDialog.getByRole('textbox', { name: '分类名称' }).fill('会议空间')
    await categoryDialog.getByRole('button', { name: '创建分类', exact: true }).click()
    await categoryDialog.waitFor({ state: 'hidden' })
    const newGroup = page.locator('.category-row').filter({ hasText: '会议空间' })
    await newGroup.getByRole('button', { name: '重命名', exact: true }).click()
    const rename = page.getByRole('dialog', { name: '重命名分类' })
    await rename.getByRole('textbox', { name: '分类名称' }).fill('会议室')
    await rename.getByRole('button', { name: '保存', exact: true }).click()
    await rename.waitFor({ state: 'hidden' })
    const renamedGroup = page.locator('.category-row').filter({ hasText: '会议室' })
    await renamedGroup.getByRole('button', { name: '添加模板', exact: true }).click()
    const createDialog = page.getByRole('dialog', { name: '新建公司模板' })
    assert.ok((await createDialog.getByRole('combobox', { name: '所属分类' }).evaluate(input => input.closest('.el-select').innerText)).includes('会议室'))
    await createDialog.getByRole('button', { name: '取消', exact: true }).click()
    await createDialog.waitFor({ state: 'hidden' })
    await renamedGroup.getByRole('button', { name: '删除', exact: true }).click()
    await page.getByRole('dialog', { name: '删除模板分类' }).getByRole('button', { name: '确认删除', exact: true }).click()
    await renamedGroup.waitFor({ state: 'hidden' })
    await page.getByRole('button', { name: '我的模板', exact: true }).click()
    await page.getByRole('button', { name: '个人产品模板', exact: true }).waitFor()
    assert.equal(await page.getByRole('button', { name: '混合式教室方案', exact: true }).count(), 0)
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth), false)
    assert.deepEqual(errors, [])
    await page.close()
  }
  for (const role of ['admin', 'project_manager', 'salesperson', 'product_manager']) {
    const page = await browser.newPage({ viewport: { width: 1024, height: 768 } })
    await page.addInitScript(value => { window.__role = value }, role)
    await page.goto(url)
    await page.getByRole('button', { name: '混合式教室方案', exact: true }).waitFor()
    const canManage = ['admin', 'project_manager'].includes(role)
    assert.equal(await page.getByRole('button', { name: '新建分类', exact: true }).count(), canManage ? 1 : 0)
    assert.equal(await page.getByRole('button', { name: '重命名', exact: true }).count(), canManage ? 2 : 0)
    const templateRow = page.locator('.template-row').filter({ hasText: '混合式教室方案' })
    assert.equal(await templateRow.getByRole('button', { name: '删除', exact: true }).count(), canManage ? 1 : 0)
    assert.equal(await templateRow.getByRole('button', { name: '拖动模板：混合式教室方案', exact: true }).count(), canManage ? 1 : 0)
    assert.equal(await templateRow.getByRole('button', { name: '移动模板：混合式教室方案', exact: true }).count(), 0)
    await templateRow.hover()
    await page.getByRole('article', { name: '模板简介' }).waitFor({ state: 'visible' })
    assert.equal(await page.getByRole('button', { name: '编辑简介', exact: true }).count(), canManage ? 1 : 0)
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: '我的模板', exact: true }).click()
    await page.getByRole('button', { name: '新建分类', exact: true }).waitFor()
    await page.close()
  }
  for(const width of [1440,1024]){
    const page=await browser.newPage({viewport:{width,height:960}})
    const errors=[]
    page.on('pageerror',error=>errors.push(error.message))
    await page.addInitScript(()=>{window.__moveFixture=true})
    await page.goto(url)
    const row=name=>page.locator('.template-row').filter({has:page.getByRole('button',{name,exact:true})})
    const category=name=>page.locator('.category-row').filter({has:page.getByRole('button',{name,exact:true})})
    const names=group=>category(group).locator('..').locator('.template-name strong').allTextContents()
    const waitSaved=()=>page.getByRole('status').filter({hasText:'的位置已保存'}).waitFor()
    const drag=async(name,target,position='before')=>{
      const bounds=await target.boundingBox()
      await page.getByRole('button',{name:'拖动模板：'+name,exact:true}).dragTo(target,{targetPosition:{x:180,y:position==='before'?5:bounds.height-5}})
      await waitSaved()
    }
    await row('模板丙').waitFor()
    await drag('模板丙',row('混合式教室方案'))
    assert.deepEqual(await names('多媒体教室'),['模板丙','混合式教室方案','模板甲','模板乙'])
    await drag('混合式教室方案',row('模板甲'),'after')
    assert.deepEqual(await names('多媒体教室'),['模板丙','模板甲','混合式教室方案','模板乙'])
    assert.deepEqual(await page.evaluate(()=>window.__requests.filter(item=>item.path.endsWith('/move')).at(-1)),{
      path:'/solution-templates/7/move',payload:{category_id:1,source_category_id:1,source_group_id:null,placement:'after',anchor_template_id:11},
    })
    // A filtered move keeps the hidden template and uses the visible row as its anchor.
    const search=page.getByRole('searchbox',{name:'搜索分类、模板名称'})
    await search.fill('模板')
    await drag('模板乙',row('模板甲'))
    await search.fill('')
    assert.deepEqual(await names('多媒体教室'),['模板丙','模板乙','模板甲','混合式教室方案'])
    await drag('混合式教室方案',category('空分类'))
    assert.deepEqual(await names('空分类'),['混合式教室方案'])
    await category('录播教室').getByRole('button',{name:'录播教室',exact:true}).click()
    await drag('模板甲',category('录播教室'))
    assert.deepEqual(await names('录播教室'),['公司产品模板','模板甲'])
    assert.equal(await row('模板甲').isVisible(),true)
    await drag('模板甲',row('公司产品模板'))
    assert.deepEqual(await names('录播教室'),['模板甲','公司产品模板'])
    await drag('模板甲',category('空分类'))
    assert.deepEqual(await names('空分类'),['混合式教室方案','模板甲'])
    // Failed requests preserve the list and display a persistent error.
    await page.evaluate(()=>{window.__moveFailure=true})
    await page.getByRole('button',{name:'拖动模板：模板甲',exact:true}).dragTo(category('多媒体教室'))
    await page.getByRole('alert').filter({hasText:'目标模板已被移动或删除'}).waitFor()
    assert.deepEqual(await names('空分类'),['混合式教室方案','模板甲'])
    await page.evaluate(()=>{window.__moveFailure=false;window.__movePending=true})
    await page.getByRole('button',{name:'拖动模板：模板甲',exact:true}).dragTo(category('多媒体教室'))
    await page.getByText('正在保存位置…',{exact:true}).first().waitFor()
    assert.equal(await page.getByRole('button',{name:'拖动模板：模板甲',exact:true}).isDisabled(),true)
    await page.getByRole('button',{name:'我的模板',exact:true}).click()
    assert.equal(await page.getByRole('button',{name:'公司模板',exact:true}).getAttribute('aria-current'),'page')
    await page.evaluate(()=>{window.__movePending=false;window.__resolveMove()})
    await waitSaved()
    assert.deepEqual(await names('多媒体教室'),['模板丙','模板乙','模板甲'])
    assert.equal(await page.getByRole('alert').count(),0)
    await page.evaluate(async()=>{await window.__router.push('/other');await window.__router.push('/solution-templates')})
    await row('模板甲').waitFor()
    assert.deepEqual(await names('多媒体教室'),['模板丙','模板乙','模板甲'])
    await page.getByRole('button',{name:'我的模板',exact:true}).click()
    await row('个人教室模板').waitFor()
    await drag('个人教室模板',row('个人产品模板'))
    assert.deepEqual(await names('个人分类'),['个人教室模板','个人产品模板'])
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false)
    assert.deepEqual(errors,[])
    await page.close()
  }
  const sourcePage=await browser.newPage({viewport:{width:1024,height:768}})
  await sourcePage.addInitScript(()=>{window.__role='project_manager';window.__sourceFailure=true})
  await sourcePage.goto(url)
  await sourcePage.locator('.category-row').filter({hasText:'多媒体教室'}).getByRole('button',{name:'添加模板',exact:true}).click()
  const create=sourcePage.getByRole('dialog',{name:'新建公司模板',exact:true})
  await create.locator('[data-ai-action="solution-template.source-picker.open"]').click()
  const picker=sourcePage.getByRole('dialog',{name:'选择来源方案',exact:true})
  await picker.getByText('来源方案暂时不可用，请重试。',{exact:true}).waitFor()
  await picker.locator('.el-loading-mask').waitFor({state:'hidden'})
  await sourcePage.evaluate(()=>{window.__sourceFailure=false})
  await picker.getByRole('button',{name:'重新加载',exact:true}).click()
  await picker.getByRole('button',{name:/已保存教室方案/}).waitFor()
  await picker.getByRole('button',{name:'产品销售',exact:true}).click()
  assert.equal(await picker.getByRole('button',{name:/已保存教室方案/}).count(),0)
  await picker.getByRole('button',{name:'全部',exact:true}).click()
  await picker.getByRole('textbox',{name:'搜索来源方案',exact:true}).fill('学校乙')
  assert.equal(await picker.getByRole('button',{name:/已保存产品方案/}).count(),0)
  await picker.getByRole('button',{name:/已保存教室方案/}).click()
  await picker.getByRole('button',{name:'确认选择',exact:true}).click()
  await picker.waitFor({state:'hidden'})
  await create.getByText('已保存教室方案',{exact:true}).waitFor()
  await create.locator('[data-ai-action="solution-template.source-picker.open"]').click()
  await picker.getByRole('button',{name:/已保存教室方案/}).waitFor()
  assert.equal(await sourcePage.evaluate(()=>window.__sourceRequests),2)
  await sourcePage.close()
  for (const [width, role, scope] of [[1440,'project_manager','company'],[1024,'project_manager','company'],[390,'salesperson','personal']]) {
    const page=await browser.newPage({viewport:{width,height:960}})
    const errors=[]
    page.on('pageerror',error=>errors.push(error.message))
    await page.addInitScript(value=>{window.__role=value},role)
    await page.goto(url)
    await page.getByRole('button',{name:'混合式教室方案',exact:true}).waitFor()
    if(scope==='personal')await page.getByRole('button',{name:'我的模板',exact:true}).click()
    const categoryName=scope==='company'?'多媒体教室':'个人分类'
    await page.locator('.category-row').filter({hasText:categoryName}).getByRole('button',{name:'添加模板',exact:true}).click()
    const dialog=page.getByRole('dialog',{name:scope==='company'?'新建公司模板':'新建我的模板',exact:true})
    await dialog.getByText('从方案模板导入',{exact:true}).click()
    await dialog.getByRole('textbox',{name:'模板名称'}).fill('测试复制')
    await dialog.getByRole('button',{name:'创建并编辑',exact:true}).click()
    await dialog.getByText('请选择方案模板',{exact:true}).waitFor()
    assert.equal(await page.evaluate(()=>window.__requests.length),0)
    const select=dialog.getByRole('combobox',{name:'方案模板'})
    await select.click()
    const options=page.locator('.el-select-dropdown:visible')
    await options.getByText('公司模板',{exact:true}).waitFor()
    await options.getByText('我的模板',{exact:true}).waitFor()
    assert.equal(await options.getByRole('option',{name:/个人产品模板/}).count(),0)
    await select.fill('个人教室')
    await options.getByRole('option',{name:/个人教室模板/}).click()
    assert.equal(await dialog.getByRole('textbox',{name:'模板名称'}).inputValue(),'个人教室模板（副本）')
    assert.equal(await dialog.getByRole('textbox',{name:'适用场景',exact:true}).inputValue(),'个人场景')
    await dialog.getByText('产品销售',{exact:true}).click()
    assert.equal(await select.inputValue(),'')
    await select.click()
    await options.getByRole('option',{name:/个人产品模板/}).waitFor()
    assert.equal(await options.getByRole('option',{name:/个人教室模板/}).count(),0)
    await options.getByRole('option',{name:/个人产品模板/}).click()
    await dialog.getByText('从空白创建',{exact:true}).click()
    await dialog.getByText('从方案模板导入',{exact:true}).click()
    assert.equal(await select.inputValue(),'')
    await select.click()
    await options.getByRole('option',{name:/混合式教室方案/}).click()
    assert.equal(await dialog.getByRole('textbox',{name:'模板名称'}).inputValue(),'混合式教室方案（副本）')
    assert.equal(await dialog.getByRole('textbox',{name:'主要设备',exact:true}).inputValue(),'智慧教学一体机\n回显大屏\n无线领夹麦')
    await dialog.getByRole('button',{name:'取消',exact:true}).click()
    const warning=page.getByRole('dialog',{name:'放弃未提交内容？',exact:true})
    await warning.getByRole('button',{name:'继续编辑',exact:true}).click()
    assert.ok(await dialog.evaluate(node=>{
      const rect=node.getBoundingClientRect();return rect.left>=0 && rect.right<=window.innerWidth+1
    }))
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false)
    await page.screenshot({path:`/tmp/mall-template-categories/import-template-${width}.png`,animations:'disabled'})
    await page.evaluate(()=>{window.__createFailure=true})
    await dialog.getByRole('button',{name:'创建并编辑',exact:true}).click()
    await dialog.getByRole('alert').getByText('来源模板已删除，请重新选择。',{exact:true}).waitFor()
    await page.evaluate(()=>{window.__createFailure=false})
    await dialog.getByRole('button',{name:'创建并编辑',exact:true}).click()
    await page.getByText('进入模板编辑',{exact:true}).waitFor()
    const request=await page.evaluate(()=>window.__requests.at(-1))
    assert.deepEqual(request,{path:'/solution-templates',payload:{
      name:'混合式教室方案（副本）',scope,business_type:'project',source_solution_id:null,source_template_id:7,
      category_id:scope==='company'?1:2,
      usage_scenarios:'常规教室，面积80平方米左右\n线上、线下学生同上一节课',
      main_equipment:'智慧教学一体机\n回显大屏\n无线领夹麦',
    }})
    assert.equal(await page.evaluate(()=>window.__sourceRequests),0,'导入模板不需要加载来源方案')
    assert.deepEqual(errors,[])
    await page.close()
  }
  }
  for (const width of [1440,1024]) {
    const page=await browser.newPage({viewport:{width,height:960}})
    const errors=[]
    page.on('pageerror',error=>errors.push(error.message))
    await page.addInitScript(()=>{window.__variantFixture=true})
    await page.goto(url)
    const row=id=>page.locator(`.template-row[data-template-id="${id}"]`)
    const overlap=async()=>{
      const box=await row(7).boundingBox()
      await page.getByRole('button',{name:'拖动模板：单班教室版本2',exact:true}).dragTo(row(7),{targetPosition:{x:180,y:box.height/2}})
    }
    await row(11).waitFor()
    await overlap()
    const merge=page.getByRole('dialog',{name:'合并模板版本',exact:true})
    await merge.getByRole('button',{name:'取消',exact:true}).click()
    assert.equal(await page.evaluate(()=>window.__requests.length),0,'取消合并不能写入')
    await page.evaluate(()=>{window.__mergeFailure=true})
    await overlap()
    await merge.getByRole('button',{name:'确认合并',exact:true}).click()
    await merge.getByText('请填写合并后的模板名称，最多 200 字',{exact:true}).waitFor()
    assert.equal(await page.evaluate(()=>window.__requests.length),0,'未填写合并名称不能写入')
    await merge.getByPlaceholder('合并后的模板名称（必填）').fill('合并后的单班教室')
    await merge.getByRole('button',{name:'确认合并',exact:true}).click()
    await page.getByRole('alert').filter({hasText:'模板位置或合并版本已变化'}).waitFor()
    assert.equal(await row(11).count(),1,'失败后保留原模板')
    await page.evaluate(()=>{window.__mergeFailure=false})
    await overlap()
    await merge.getByPlaceholder('合并后的模板名称（必填）').fill('合并后的单班教室')
    await merge.getByRole('button',{name:'确认合并',exact:true}).click()
    await row(7).getByText('2 个版本',{exact:true}).waitFor()
    assert.equal(await page.evaluate(()=>window.__requests.at(-1).payload.group_name),'合并后的单班教室')
    assert.equal(await row(11).count(),0)
    await row(7).hover()
    const preview=page.getByRole('article',{name:'模板简介'})
    await preview.waitFor()
    assert.equal(await preview.getByLabel('总预算价',{exact:true}).locator('strong').innerText(),'¥123,456.78')
    await mkdir('/tmp/mall-template-variants',{recursive:true})
    await preview.getByRole('combobox',{name:'切换第2项设备',exact:true}).click()
    const menu=page.locator('.el-popper.template-variant-select-menu:visible')
    await menu.getByRole('option',{name:'回显大屏 2',exact:true}).hover()
    await page.waitForTimeout(300)
    assert.equal(await preview.isVisible(),true,'移入设备菜单时简介不能自动消失')
    await page.screenshot({path:`/tmp/mall-template-variants/menu-${width}.png`,animations:'disabled'})
    await menu.getByRole('option',{name:'回显大屏 2',exact:true}).click()
    await preview.getByRole('heading',{name:'合并后的单班教室',exact:true}).waitFor()
    await row(11).getByRole('button',{name:'合并后的单班教室',exact:true}).waitFor()
    assert.equal(await preview.locator('.is-version .el-select__placeholder').innerText(),'单班教室版本2')
    assert.equal(await preview.getByLabel('总预算价',{exact:true}).locator('strong').innerText(),'¥135,790.12','预算价随实际版本同步切换')
    assert.equal(await preview.locator('.equipment-choice').count(),1,'只有差异产品显示下拉框')
    await preview.getByRole('combobox',{name:'切换第2项设备',exact:true}).focus()
    await page.mouse.move(5,5)
    await page.waitForTimeout(300)
    assert.equal(await preview.isVisible(),true,'选择设备时简介不能自动消失')
    await page.screenshot({path:`/tmp/mall-template-variants/selected-${width}.png`,animations:'disabled'})
    await preview.getByRole('combobox',{name:'切换模板版本',exact:true}).click()
    await menu.waitFor()
    await page.keyboard.press('Escape')
    await menu.waitFor({state:'hidden'})
    assert.equal(await preview.isVisible(),true,'第一次 Esc 只关闭下拉菜单')
    await page.keyboard.press('Escape')
    await preview.waitFor({state:'hidden'})
    await row(11).hover()
    await preview.waitFor()
    await preview.getByRole('combobox',{name:'切换模板版本',exact:true}).click()
    await menu.waitFor()
    await page.mouse.click(5,5)
    await preview.waitFor({state:'hidden'})
    await menu.waitFor({state:'hidden'})
    await row(11).hover()
    await preview.waitFor()
    await preview.getByRole('button',{name:'编辑简介',exact:true}).click()
    const editor=page.getByRole('dialog',{name:'编辑模板简介',exact:true})
    assert.equal(await editor.getByRole('textbox',{name:'主要设备',exact:true}).inputValue(),'智慧教学一体机\n回显大屏 2\n无线领夹麦')
    await editor.getByRole('button',{name:'取消',exact:true}).click()
    await editor.waitFor({state:'hidden'})
    await row(11).getByRole('button',{name:'拆出当前版本',exact:true}).click()
    await page.getByRole('dialog',{name:'拆分模板版本',exact:true}).getByRole('button',{name:'拆出当前版本',exact:true}).click()
    await row(7).waitFor()
    await row(11).waitFor()
    await row(7).getByRole('button',{name:'混合式教室方案',exact:true}).waitFor()
    await row(11).getByRole('button',{name:'单班教室版本2',exact:true}).waitFor()
    assert.equal(await page.getByText('2 个版本',{exact:true}).count(),0)
    assert.deepEqual(errors,[])
    await page.close()
  }
  {
    const page=await browser.newPage({viewport:{width:1440,height:960}})
    await page.addInitScript(()=>{window.__variantFixture=true;window.__variantGrouped=true;window.__role='salesperson'})
    await page.goto(url)
    const row=page.locator('.template-row[data-template-id="7"]')
    await row.getByText('2 个版本',{exact:true}).waitFor()
    assert.equal(await row.locator('.template-drag-handle').count(),0)
    assert.equal(await row.getByRole('button',{name:'拆出当前版本',exact:true}).count(),0)
    await row.hover()
    const preview=page.getByRole('article',{name:'模板简介'})
    await preview.getByRole('combobox',{name:'切换第2项设备',exact:true}).click()
    await page.locator('.el-popper.template-variant-select-menu:visible').getByRole('option',{name:'回显大屏 2',exact:true}).click()
    assert.equal(await preview.getByRole('button',{name:'编辑简介',exact:true}).count(),0)
    await page.keyboard.press('Escape')
    await page.getByRole('button',{name:'合并后的单班教室',exact:true}).click()
    await page.getByText('进入模板编辑',{exact:true}).waitFor()
    assert.ok((await page.evaluate(()=>window.__router.currentRoute.value.path)).endsWith('/11/edit'),'查看打开选中的实际版本')
    assert.equal(await page.evaluate(()=>window.__requests.length),0,'只读用户切换版本不写数据')
    await page.close()
  }
  {
    const page=await browser.newPage({viewport:{width:1024,height:768}})
    await page.addInitScript(()=>{window.__variantFixture=true;window.__variantGrouped=true;window.__variantLongFixture=true})
    await page.goto(url)
    await page.locator('.template-row[data-template-id="7"]').hover()
    const preview=page.getByRole('article',{name:'模板简介'})
    const select=preview.getByRole('combobox',{name:'切换第2项设备',exact:true})
    await select.click()
    const menu=page.locator('.el-popper.template-variant-select-menu:visible')
    const option=menu.getByRole('option',{name:'超高清回显大屏（支持多种信号接入、远程控制与课堂互动显示）',exact:true})
    await option.waitFor()
    const bounds=await menu.boundingBox()
    assert.ok(bounds.x>=0 && bounds.x+bounds.width<=1024,'长名称菜单不能超出屏幕')
    assert.equal(await option.evaluate(element=>element.scrollWidth<=element.clientWidth),true,'长名称选项不能被横向裁切')
    await page.screenshot({path:'/tmp/mall-template-variants/menu-long-name.png',animations:'disabled'})
    await page.keyboard.press('End')
    await page.keyboard.press('Enter')
    await page.locator('.template-row[data-template-id="11"]').waitFor()
    assert.equal(await preview.locator('.equipment-choice').first().locator('.el-select__placeholder').innerText(),'超高清回显大屏（支持多种信号接入、远程控制与课堂互动显示）')
    assert.equal(await preview.evaluate(element=>element.scrollWidth<=element.clientWidth),true)
    await page.screenshot({path:'/tmp/mall-template-variants/selected-long-name.png',animations:'disabled'})
    await preview.getByRole('combobox',{name:'切换第4项设备',exact:true}).click()
    await menu.getByRole('option',{name:'不配置此设备',exact:true}).click()
    await page.locator('.template-row[data-template-id="7"]').waitFor()
    assert.equal(await preview.locator('.equipment-choice').last().locator('.el-select__placeholder').innerText(),'不配置此设备','空值是有效设备选项，不能显示成请选择')
    await page.close()
  }
  {
    const page=await browser.newPage({viewport:{width:390,height:844}})
    await page.addInitScript(()=>{window.__variantFixture=true;window.__variantGrouped=true})
    await page.goto(url)
    await page.getByRole('button',{name:'混合式教室方案',exact:true}).waitFor()
    await page.getByRole('button',{name:'单班教室版本2',exact:true}).waitFor()
    assert.equal(await page.locator('.template-drag-handle').count(),0,'手机保持原列表形式')
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false)
    await page.close()
  }
  console.log(process.argv.includes('--variants-only')
    ? '模板合并版本/下拉回归通过：设备与版本切换、只读查看、长名称、无设备选项、Esc 与外部关闭，以及桌面/窄屏/手机回归。'
    : '模板分类/合并版本通过：拖动叠放、取消/失败保留、差异设备切换、实际版本编辑/查看、拆分、只读权限、排序和跨分类移动、原有创建/复制及桌面/窄屏回归。')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
