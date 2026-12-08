import assert from 'node:assert/strict';
import {writeFile, mkdir, mkdtemp} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'vite';
const {chromium}=await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = fileURLToPath(new URL('../',import.meta.url));
const out = (process.env.MALL_TEST_OUTPUT ? resolve(process.env.MALL_TEST_OUTPUT) : await mkdtemp(join(tmpdir(),'mall-catalog-'))) + '/';
await mkdir(out,{recursive:true});
console.log('Test artifacts: '+out);
const fixture=`
import {createApp,h,ref} from 'vue';
import {createPinia} from 'pinia';
import {createRouter,createWebHashHistory,RouterView} from 'vue-router';
import ElementPlus from 'element-plus';
import * as icons from '@element-plus/icons-vue';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import MallHome from '/src/pages/MallHome.vue';
import CartList from '/src/pages/CartList.vue';
import SolutionDetail from '/src/pages/SolutionDetail.vue';
import CartSolutionPicker from '/src/components/solution/CartSolutionPicker.vue';
import {useAuthStore} from '/src/stores/auth.js';
const Picker={setup(){const active=ref(false);return()=>h('div',[h('button',{onClick:()=>active.value=true},'从购物车选品'),h(CartSolutionPicker,{active:active.value,roomName:'测试教室',onConfirm:rows=>window.__confirmed=rows,onSelectionChange:rows=>window.__selection=rows})])}};
const router=createRouter({history:createWebHashHistory(),routes:[{path:'/mall',component:MallHome},{path:'/cart',component:CartList},{path:'/picker',component:Picker},{path:'/projects',component:{render:()=>h('p','项目列表')}},{path:'/opportunity/:opportunityId/solution/:solutionId',component:{render:()=>h(SolutionDetail,{ref:vm=>window.__solutionState=vm?.$?.setupState})}}]});
const pinia=createPinia();useAuthStore(pinia).user={id:910001,userId:'isolated-review',name:'隔离体验',roles:['admin'],permissions:['*']};
const app=createApp({render:()=>h('div',[h('p',{style:'padding:6px 16px;background:#eff6ff;font-size:12px'},'隔离体验 · 模拟接口数据'),h(RouterView)])});
app.use(pinia).use(router).use(ElementPlus);for(const [name,icon]of Object.entries(icons))app.component(name,icon);app.mount('#app');
`;
const server=await createServer({root,cacheDir:out+'vite-cache',base:'/',server:{host:'127.0.0.1',port:0,hmr:false,watch:null},plugins:[{name:'experience-fixture',resolveId:id=>id==='/__experience.js'?id:null,load:id=>id==='/__experience.js'?fixture:null,configureServer(v){v.middlewares.use((req,res,next)=>{if(req.url!='/__experience')return next();res.setHeader('Content-Type','text/html');res.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><div id="app"></div><script type="module" src="/__experience.js"></script></html>')})}}]});
await server.listen();
const origin=`http://127.0.0.1:${server.httpServer.address().port}`;
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined});
const results=[];
const categories=[{id:1,name:'办公设备',product_count:2,children:[{id:2,name:'教学设备',product_count:2,children:[]}]}];
const product=(id,name)=>({id,name,full_name:name,short_name:name,status:'active',brand:'迈杰',model:'REVIEW-'+id,guide_price:100,display_price:100,display_price_label:'媒体价格',unit:'台',category_id:2,category_path:['办公设备','教学设备'],media:[],is_commodity:false});
const old=product(101,'讲台A'),fresh=product(102,'显示屏B');
const item={id:1,product_id:101,quantity:0.5,unit_price:100,subtotal:50,display_price:100,display_subtotal:50,selected:true,snapshot_json:{name:'讲台A',unit:'台'}};
const summary=rows=>({items:rows,total_count:rows.reduce((s,x)=>s+x.quantity,0),selected_count:rows.filter(x=>x.selected).reduce((s,x)=>s+x.quantity,0),selected_amount:rows.filter(x=>x.selected).reduce((s,x)=>s+x.quantity*x.unit_price,0)});
async function open(hash,handler,width=1440){const page=await browser.newPage({viewport:{width,height:960}});page.setDefaultTimeout(30000);const requests=[],errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort());
await page.route('**/api/**',async route=>{const u=new URL(route.request().url());if(!u.pathname.startsWith('/api/'))return route.continue();const req={path:u.pathname.replace('/api/maijie-mall',''),query:Object.fromEntries(u.searchParams),method:route.request().method(),body:route.request().postDataJSON()};requests.push(req);let answer=await handler?.(req);if(answer?.handled)return route.fulfill(answer.handled);let data=answer?.data;if(data===undefined){if(req.path==='/categories')data=categories;else if(req.path==='/mall-price-preference')data={price_type:'market_reference',price_label:'媒体价格'};else if(req.path==='/products')data={items:[old],total:1};else if(req.path.startsWith('/products/'))data=Number(req.path.split('/').at(-1))===102?fresh:old;else if(req.path==='/cart-items')data=summary([item]);else data={items:[]};}await route.fulfill({json:{success:true,data}}).catch(()=>{});});await page.goto(origin+'/__experience#'+hash);return {page,requests,errors};}
async function scenario(name,fn){if(process.env.ONLY && !name.includes(process.env.ONLY))return;try{const data=await fn();await writeFile(out+'raw-'+name+'.json',JSON.stringify(data,null,2));validate(name,data);results.push({name,status:'passed',...data});console.log(JSON.stringify(results.at(-1)))}catch(e){results.push({name,status:'harness-error',error:e.stack});console.log(JSON.stringify(results.at(-1)))}await writeFile(out+(process.env.ONLY ? 'findings-'+process.env.ONLY+'.json' : 'findings.json'),JSON.stringify(results,null,2));}
function validate(name,data){
 assert.deepEqual(data.errors,[]);
 if(name==='search-enter-stale-result')assert.ok(data.dialog.includes('显示屏B')&&!data.dialog.includes('讲台A'));
 if(name==='search-refresh-state'){assert.equal(data.after.keyword,'显示屏B');assert.ok(data.after.url.includes('keyword='));}
 if(name==='price-preference-failure'){assert.ok(data.requests.includes('/products'));assert.ok(data.body.includes('讲台A'));}
 if(name==='empty-categories-discount-products')assert.ok(data.productRequests.some(r=>r.query.discount==='1'));
 if(name==='cart-fractional-quantity-to-solution')assert.equal(data.selected[0].quantity,.5);
 if(name==='cart-load-failure-empty-state'){assert.ok(data.body.includes('重新加载购物车'));assert.ok(!data.body.includes('购物车还是空的'));}
 if(name==='cart-overlapping-quantity-updates'){assert.equal(data.finalStored,3);assert.equal(Number(data.visible),3);}
 if(name==='fractional-cart-full-solution')assert.equal(data.items[0].quantity,.5);
 if(name==='cart-control-labels-and-narrow-layout'){assert.ok(data.aria.includes('讲台A数量'));assert.ok(data.aria.includes('移除讲台A'));assert.ok(data.layout.scroll<=data.layout.viewport);}
}
try{
await scenario('search-enter-stale-result',async()=>{const x=await open('/mall',async req=>{if(req.path==='/products'&&req.query.keyword){await new Promise(r=>setTimeout(r,1200));return {data:{items:[fresh],total:1}}}});await x.page.getByText('讲台A',{exact:true}).first().waitFor();const input=x.page.getByPlaceholder('搜索商品名称、型号、品牌...');await input.fill('显示屏B');await input.press('Enter');await x.page.getByRole('dialog').waitFor();const dialog=await x.page.getByRole('dialog').innerText();await x.page.screenshot({path:out+'search-enter-wrong-product.png',fullPage:true});await x.page.waitForTimeout(1400);const data={keyword:await input.inputValue(),dialog,detailRequests:x.requests.filter(r=>/^\/products\/\d+$/.test(r.path)),errors:x.errors};await x.page.close();return data;});
await scenario('search-refresh-state',async()=>{const x=await open('/mall',req=>req.path==='/products'&&req.query.keyword?{data:{items:[fresh],total:1}}:undefined);await x.page.getByText('讲台A',{exact:true}).first().waitFor();const input=x.page.getByPlaceholder('搜索商品名称、型号、品牌...');await input.fill('显示屏B');await x.page.getByText('显示屏B',{exact:true}).first().waitFor();const before={url:x.page.url(),keyword:await input.inputValue()};await x.page.reload();await x.page.getByText('显示屏B',{exact:true}).first().waitFor();const data={before,after:{url:x.page.url(),keyword:await input.inputValue()},errors:x.errors};await x.page.close();return data;});
await scenario('price-preference-failure',async()=>{const x=await open('/mall',req=>req.path==='/mall-price-preference'?{handled:{status:503,json:{success:false,message:'价格偏好服务暂不可用'}}}:undefined);await x.page.getByText('价格偏好服务暂不可用',{exact:true}).waitFor();await x.page.waitForTimeout(600);await x.page.screenshot({path:out+'price-preference-failure.png',fullPage:true});const data={requests:x.requests.map(r=>r.path),body:await x.page.locator('body').innerText(),errors:x.errors};await x.page.close();return data;});
await scenario('empty-categories-discount-products',async()=>{const x=await open('/mall',req=>req.path==='/categories'?{data:[]}:undefined);await x.page.getByRole('button',{name:'折扣商品',exact:true}).click();await x.page.waitForTimeout(500);await x.page.screenshot({path:out+'empty-categories-discount.png',fullPage:true});const data={url:x.page.url(),productRequests:x.requests.filter(r=>r.path==='/products'),body:await x.page.locator('body').innerText(),errors:x.errors};await x.page.close();return data;});
await scenario('cart-fractional-quantity-to-solution',async()=>{const x=await open('/picker');await x.page.getByRole('button',{name:'从购物车选品',exact:true}).click();await x.page.getByText('讲台A',{exact:true}).waitFor();await x.page.getByRole('button',{name:'确认添加到测试教室',exact:true}).click();await x.page.screenshot({path:out+'cart-fractional-quantity.png',fullPage:true});const data={source:item,selected:await x.page.evaluate(()=>window.__confirmed),body:await x.page.locator('body').innerText(),errors:x.errors};await x.page.close();return data;});
await scenario('cart-load-failure-empty-state',async()=>{const x=await open('/cart',req=>req.path==='/cart-items'?{handled:{status:503,json:{success:false,message:'购物车服务暂不可用'}}}:undefined);await x.page.getByText('购物车服务暂不可用',{exact:true}).waitFor();await x.page.waitForTimeout(300);await x.page.screenshot({path:out+'cart-error-empty.png',fullPage:true});const data={body:await x.page.locator('body').innerText(),errors:x.errors};await x.page.close();return data;});
await scenario('cart-overlapping-quantity-updates',async()=>{let stored={...item,quantity:1,subtotal:100,display_subtotal:100};const x=await open('/cart',async req=>{if(req.path==='/cart-items')return {data:summary([structuredClone(stored)])};if(req.path==='/cart-items/1'&&req.method==='PUT'){await new Promise(r=>setTimeout(r,req.body.quantity===2?1000:60));stored={...stored,quantity:req.body.quantity,subtotal:req.body.quantity*100,display_subtotal:req.body.quantity*100};return {data:structuredClone(stored)}}});const input=x.page.getByRole('spinbutton');await input.waitFor();await input.fill('2');await input.press('Tab');await x.page.waitForTimeout(100);await input.fill('3');await input.press('Tab');await x.page.waitForTimeout(1600);await x.page.screenshot({path:out+'cart-overlapping-quantity.png',fullPage:true});const data={requested:x.requests.filter(r=>r.method==='PUT'),lastUserValue:3,finalStored:stored.quantity,visible:await input.inputValue(),errors:x.errors};await x.page.close();return data;});
await scenario('fractional-cart-full-solution',async()=>{const x=await open('/opportunity/1/solution/1',req=>{if(req.path==='/opportunities/1')return {data:{id:1,name:'隔离测试项目',order_type:'产品销售',owner_id:910001}};if(req.path==='/solutions/1')return {data:{id:1,name:'隔离测试方案',version_no:0,review_status:'draft',opportunity_order_type:'产品销售',created_by_id:910001,opportunity_id:1,discount:1,quote_units:[],items:[]}};if(req.path.endsWith('/working-draft'))return {data:null};if(req.path.endsWith('/auxiliary-fees'))return {data:{auxiliary_fees:{},revision:0}};});await x.page.waitForFunction(()=>window.__solutionState?.draftReady);await x.page.getByRole('button',{name:'添加产品',exact:true}).click();await x.page.getByRole('radio',{name:'购物车',exact:true}).locator('..').click();await x.page.locator('.cart-picker-short-name').getByText('讲台A',{exact:true}).waitFor();await x.page.getByRole('button',{name:/确认添加.*产品清单/}).click();await x.page.waitForFunction(()=>window.__solutionState?.items?.length>0);await x.page.screenshot({path:out+'fractional-full-solution.png',fullPage:true});const data={sourceQuantity:0.5,items:await x.page.evaluate(()=>window.__solutionState.items),errors:x.errors};await x.page.close();return data;});
await scenario('cart-control-labels-and-narrow-layout',async()=>{const x=await open('/cart',null,390);await x.page.getByText('讲台A',{exact:true}).waitFor();await x.page.screenshot({path:out+'cart-mobile.png',fullPage:true});const data={aria:await x.page.locator('body').ariaSnapshot(),layout:await x.page.evaluate(()=>({viewport:innerWidth,scroll:document.documentElement.scrollWidth,overflows:[...document.querySelectorAll('body *')].filter(el=>el.getBoundingClientRect().right>innerWidth+1).map(el=>({tag:el.tagName,class:el.className,right:el.getBoundingClientRect().right,width:el.getBoundingClientRect().width})).slice(0,20)})),errors:x.errors};await x.page.close();return data;});
}finally{await browser.close();await server.close();}

assert.ok(results.every(r=>r.status==='passed'),JSON.stringify(results.filter(r=>r.status!=='passed')));
