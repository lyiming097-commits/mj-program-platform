<script setup>
import {computed,ref,onMounted,onBeforeUnmount,defineAsyncComponent,nextTick,watch} from 'vue';
import {CalendarDays,ListTodo,ChartGantt,Factory,ArrowLeftRight,ChartColumn,Layers,TriangleAlert,Workflow,Settings,Menu,X} from '@lucide/vue';
import {PlatformTopBar,PlatformSidebar,startSessionKeepAlive,loginSessionIdentityKey} from '@platform-ui';
import {backdropDismiss as vBackdropDismiss} from '@platform-ui/backdrop-dismiss.js';
import {apiGet,apiPost,EMBED_AUTH_REQUIRED_EVENT} from './api.js';
import {loadLoginSession,saveLoginSession,validateLoginSession,clearLoginSession,logoutLoginSession,LOGIN_SESSION_CHANGE_EVENT} from './session.js';
import {provideProductionBusiness} from './composables/procurement-business.js';
import {createProcurementToast,provideProcurementToast} from './composables/useProcurementToast.js';
import {useModalFocus} from './composables/useModalFocus.js';
import UnsavedChangesDialog from './components/UnsavedChangesDialog.vue';
import Loading from './components/common/ProcurementLoadingState.vue';
import SchedulingIntegrationState from './components/common/SchedulingIntegrationState.vue';
import {createProcurementBridge,embedSearch} from './embedded/procurement-bridge.js';
const Workspace=defineAsyncComponent({loader:()=>import('./workspaces/WorkshopSchedulingWorkspace.vue'),loadingComponent:Loading,delay:0});
const SettingsWorkspace=defineAsyncComponent({loader:()=>import('./workspaces/SettingsWorkspace.vue'),loadingComponent:Loading,delay:0});
const ProcessRoutesWorkspace=defineAsyncComponent({loader:()=>import('./workspaces/ProcessRoutesWorkspace.vue'),loadingComponent:Loading,delay:0});
const path=ref(location.pathname),search=ref(location.search),session=ref(loadLoginSession()),loading=ref(true),error=ref(''),denied=ref(false),ready=ref(false);
const dirty=ref(false),busy=ref(false),child=ref(null),discardOpen=ref(false),mobileOpen=ref(false),mobilePanel=ref(null),proxyStopping=ref(false);
const embedded=window.parent!==window&&new URLSearchParams(location.search).get('embedded')!=='0';
const procurementEmbedded=window.parent!==window&&new URLSearchParams(location.search).get('embed')==='procurement';
const hostSuspended=ref(false),hostFrozen=ref(false),authRequired=ref(false);
const suspended=computed(()=>discardOpen.value||hostSuspended.value||hostFrozen.value);
const media=matchMedia('(min-width:768px)'),desktop=ref(media.matches);
const state=ref({context:{account:'',userId:''},server:{ledgers:[],access:{roles:[]},session:null}});
provideProductionBusiness({state});const toast=provideProcurementToast(createProcurementToast()),notices=toast.notices;
const host=createProcurementBridge({
 getState:()=>({dirty:dirty.value,busy:busy.value||loading.value,status:authRequired.value?'auth':loading.value?'initializing':denied.value?'denied':error.value?'error':ready.value?'ready':'initializing',message:error.value}),
 onNavigate:async target=>{
  if(busy.value||loading.value||dirty.value)return {ok:false,message:'当前排程仍有未保存修改或正在办理，请先完成操作。'};
  history.replaceState(history.state,'',host.canonicalPath(target));syncLocation();hostFrozen.value=false;
  await nextTick();return {ok:true};
 },
 onPrepareLeave:async abandon=>{
  if(busy.value||loading.value)return {ok:false,message:'生产排程正在读取或提交，请稍后再离开。'};
  hostFrozen.value=true;await nextTick();
  if(busy.value||loading.value||dirty.value&&!abandon){hostFrozen.value=false;return {ok:false,message:'生产排程有未保存修改，请确认后再离开。'};}
  if(abandon){child.value?.discard?.();discardOpen.value=false;pendingAction=null;await nextTick();}
  if(busy.value||loading.value||dirty.value){hostFrozen.value=false;return {ok:false,message:'排程状态已变化，当前草稿仍保留，请重新检查。'};}
  return {ok:true};
 },
 onResume:()=>{hostFrozen.value=false;},onSuspend:value=>{hostSuspended.value=value;},
});
watch([dirty,busy,loading,ready,error,denied,authRequired],()=>host.publish(),{flush:'sync'});
const params=computed(()=>new URLSearchParams(search.value)),settings=computed(()=>path.value.includes('/settings/'));
const processRoutes=computed(()=>path.value.includes('/process-routes/'));
const view=computed(()=>processRoutes.value?'process-routes':settings.value?'settings':procurementEmbedded?(params.value.get('apsView')==='gantt'?'gantt':'tasks'):desktop.value?(params.value.get('apsView')||'legacy'):'legacy');
const labels={legacy:'原有排单',tasks:'任务列表',gantt:'甘特排程',resources:'部门资源',allocation:'资源调配',capacity:'产能负荷',plans:'排程方案',exceptions:'生产异常'};
const item=(id,icon)=>({id,label:id==='legacy'&&desktop.value?'车间排单':labels[id],icon,path:'/production-scheduling/workshop-scheduling/'+(id==='legacy'?'':'?apsView='+id)});
const sections=computed(()=>[
 {id:'execution',label:'车间执行',items:[item('legacy',Factory)]},
 ...(desktop.value?[{id:'workbench',label:'排程工作台',items:[item('tasks',ListTodo),item('gantt',ChartGantt),item('plans',Layers)]},
 {id:'resources',label:'资源与产能',items:[item('resources',Factory),item('allocation',ArrowLeftRight),item('capacity',ChartColumn)]},
 {id:'exceptions',label:'异常处理',items:[item('exceptions',TriangleAlert)]}]:[]),
 {id:'configuration',label:'应用设置',items:[...(desktop.value?[{id:'process-routes',label:'工艺工时',icon:Workflow,path:'/production-scheduling/process-routes/'}]:[]),{id:'settings',label:'设置',icon:Settings,path:'/production-scheduling/settings/'}]},
]);
const sidebarItems=computed(()=>sections.value.flatMap(section=>section.items));
// Auth renewal headers synchronously publish a local session event before
// validateLoginSession resolves. Establish the identity before listening.
let sequence=0,identity=loginSessionIdentityKey(session.value),stopKeepAlive,pendingAction,disposed=false;
const historyKey='__production_schedulingHistoryIndex';let historyIndex=Number(history.state?.[historyKey]||0),restoring=null,queuedDelta=null;
history.replaceState({...history.state,[historyKey]:historyIndex},'');
useModalFocus(mobileOpen,mobilePanel,{onEscape:()=>mobileOpen.value=false});
function reset(){sequence++;ready.value=false;state.value={context:{account:'',userId:''},server:{ledgers:[],access:{roles:[]},session:null}};dirty.value=false;busy.value=false;discardOpen.value=false;toast.clear();}
function syncLocation(){const url=new URL(location.href);if(procurementEmbedded){history.replaceState(history.state,'',host.canonicalPath(url));path.value=location.pathname;search.value=location.search;return;}for(const key of ['ledgerId','apsLedger'])url.searchParams.delete(key);if(desktop.value&&url.pathname.includes('/settings/')&&url.searchParams.get('tab')==='process'){url.pathname='/production-scheduling/process-routes/';url.searchParams.delete('tab');}if(url.href!==location.href)history.replaceState(history.state,'',url);path.value=location.pathname;search.value=location.search;mobileOpen.value=false;}
function requestLeave(action){if(busy.value){toast.warning('正在提交，请完成后再离开。');return false;}if(discardOpen.value)return false;if(!dirty.value){action();return true;}pendingAction=action;discardOpen.value=true;return true;}
function discard(){const action=pendingAction;pendingAction=null;child.value?.discard?.();dirty.value=false;discardOpen.value=false;action?.();}
function go(target,replace=false){const url=new URL(typeof target==='string'?target:target.path,location.origin);
 if(procurementEmbedded){
  if(url.origin!==location.origin||!url.pathname.startsWith('/production-scheduling/'))return;
  if(url.pathname==='/production-scheduling/workshop-scheduling/'&&['tasks','gantt'].includes(url.searchParams.get('apsView')))host.navigate(url.pathname+embedSearch(url.search));
  else {url.searchParams.delete('embed');url.searchParams.delete('embedInstance');const popup=window.open(url.href,'_blank');if(popup)popup.opener=null;else toast.warning('浏览器阻止了新窗口，请允许弹出窗口后重试。');}
  return;
 }
 if(url.origin!==location.origin||!url.pathname.startsWith('/production-scheduling/')){location.assign(url.href);return;}for(const key of ['ledgerId','apsLedger'])url.searchParams.delete(key);if(replace)history.replaceState({...history.state,[historyKey]:historyIndex},'',url);else if(url.href!==location.href)history.pushState({[historyKey]:++historyIndex},'',url);syncLocation();}
function navigate(target,replace=false){requestLeave(()=>go(target,replace));}
async function refresh(){const current=++sequence;loading.value=true;ready.value=false;error.value='';denied.value=false;authRequired.value=false;
 try{const validated=await validateLoginSession(loadLoginSession());if(current!==sequence||disposed)return;
  session.value=validated;identity=loginSessionIdentityKey(validated);saveLoginSession(validated,{broadcast:false});
  if(validated.canUseSystemAdmin!==true){denied.value=true;error.value='生产排程目前仅对白名单用户开放';return;}
  const data=await apiGet('/api/production-scheduling/bootstrap');if(current!==sequence||disposed)return;
  if(data.session?.canUseSystemAdmin!==true)throw Object.assign(new Error('生产排程目前仅对白名单用户开放'),{status:403});
  session.value={...validated,...data.session};
  const workspaceId=data.workspace?.id||data.ledgers?.find(x=>x.enabled!==false)?.id||'all';
  state.value={context:{account:workspaceId,userId:session.value.userId},server:{session:session.value,ledgers:data.ledgers||[],access:data.access,preferences:data.preferences,integrations:data.integrations,workspace:data.workspace}};
  syncLocation();
  ready.value=true;
 }catch(e){if(current!==sequence)return;if(e.status===401){clearLoginSession();if(procurementEmbedded){authRequired.value=true;host.authRequired();return;}location.assign('/auth/?next='+encodeURIComponent(location.pathname+location.search));return;}denied.value=e.status===403;
  error.value=([404,502].includes(e.status)||e.status===503&&!e.code)?'生产排程接口尚未就绪。新后端首次安装后可使用，请联系平台维护人员。':e.message||'初始化失败，请重试。';
 }finally{if(current===sequence)loading.value=false;}}
function onSession(event){const next=event?.detail?.session??loadLoginSession(),nextIdentity=loginSessionIdentityKey(next);
 const changed=nextIdentity!==identity||next?.canUseSystemAdmin!==session.value?.canUseSystemAdmin;
 if(changed){reset();identity=nextIdentity;session.value=next;void refresh();}
 else session.value=next;}
function beforeUnload(e){if(dirty.value||busy.value){e.preventDefault();e.returnValue='';}}
function embeddedAuthRequired(){if(!procurementEmbedded)return;reset();loading.value=false;authRequired.value=true;host.authRequired();}
function pop(event){if(procurementEmbedded)return;const next=Number(event.state?.[historyKey]);if(restoring!==null){if(next===restoring){restoring=null;const d=queuedDelta;queuedDelta=null;if(d)history.go(d);}return;}
 if((dirty.value||busy.value)&&Number.isInteger(next)&&next!==historyIndex){const delta=next-historyIndex;restoring=historyIndex;history.go(-delta);requestLeave(()=>{if(restoring!==null)queuedDelta=delta;else history.go(delta);});return;}
 if(Number.isInteger(next))historyIndex=next;syncLocation();}
function resize(){desktop.value=media.matches;if(desktop.value)mobileOpen.value=false;}
async function logout(){requestLeave(async()=>{try{await logoutLoginSession();reset();location.assign('/auth/');}catch(e){toast.error(e.message);}});}
function stopProxy(){if(!session.value?.isProxying)return;requestLeave(async()=>{proxyStopping.value=true;try{const data=await apiPost('/api/auth/proxy/stop');reset();saveLoginSession({...loadLoginSession(),...data});location.reload();}catch(e){toast.error(e.message);}finally{proxyStopping.value=false;}});}
onMounted(async()=>{addEventListener('beforeunload',beforeUnload);addEventListener('popstate',pop);addEventListener(LOGIN_SESSION_CHANGE_EVENT,onSession);addEventListener(EMBED_AUTH_REQUIRED_EVENT,embeddedAuthRequired);media.addEventListener('change',resize);await refresh();if(disposed)return;
 stopKeepAlive=startSessionKeepAlive({shouldRun:()=>!!loadLoginSession(),validate:()=>validateLoginSession(loadLoginSession()),onValidated:next=>{if(loginSessionIdentityKey(next)!==identity||next.canUseSystemAdmin!==true){reset();void refresh();}else{session.value={...session.value,...next};saveLoginSession(session.value,{broadcast:false});}},onError:e=>{reset();error.value=e.message;loading.value=false;if(e.status===401){clearLoginSession();if(procurementEmbedded){authRequired.value=true;host.authRequired();}else location.assign('/auth/');}}});});
onBeforeUnmount(()=>{disposed=true;sequence++;host.dispose();stopKeepAlive?.();removeEventListener('beforeunload',beforeUnload);removeEventListener('popstate',pop);removeEventListener(LOGIN_SESSION_CHANGE_EVENT,onSession);removeEventListener(EMBED_AUTH_REQUIRED_EVENT,embeddedAuthRequired);media.removeEventListener('change',resize);toast.clear();});
</script>
<template>
 <div class="ps-app" :class="{'is-embedded':embedded,'is-procurement-embedded':procurementEmbedded}" :inert="hostSuspended||hostFrozen||undefined">
  <PlatformTopBar v-if="!embedded&&!procurementEmbedded" fixed :session="session" brand-title="迈杰教育科技" :show-menu-button="true" :show-feedback-action="false" :proxy-stopping="proxyStopping" @toggle-menu="mobileOpen=!mobileOpen" @navigate="navigate" @logout="logout" @stop-proxy="stopProxy"/>
  <PlatformSidebar v-if="ready&&desktop&&!procurementEmbedded" fixed module-title="生产排程" :module-icon="CalendarDays" :items="sidebarItems" :active-item-id="view" @item-click="navigate"/>
  <template v-if="mobileOpen&&ready&&!desktop"><div class="ps-mobile-mask" v-backdrop-dismiss="()=>mobileOpen=false"/><div ref="mobilePanel" class="ps-mobile-panel" role="dialog" aria-modal="true" aria-label="生产排程导航"><button class="pm-icon-button" aria-label="关闭导航" @click="mobileOpen=false"><X :size="20"/></button><PlatformSidebar module-title="生产排程" :module-icon="CalendarDays" :sections="sections" :active-item-id="view" @item-click="navigate"/></div></template>
  <main class="ps-main" :class="{'ps-with-sidebar':ready&&desktop&&!procurementEmbedded}">
   <Loading v-if="loading" label="正在初始化生产排程…"/>
   <section v-else-if="error" class="ps-start-state" role="alert"><h1>{{denied?'暂无访问资格':'生产排程暂不可用'}}</h1><p>{{error}}</p><button class="pm-button" @click="refresh">重新检查</button></section>
   <template v-else-if="ready">
    <header v-if="!desktop&&!procurementEmbedded" class="ps-context"><button v-if="embedded" class="pm-icon-button" aria-label="打开导航" @click="mobileOpen=true"><Menu :size="20"/></button><strong>{{processRoutes?'工艺工时':settings?'应用设置':labels[view]||'原有排单'}}</strong><SchedulingIntegrationState class="ps-integration-state"/></header>
    <ProcessRoutesWorkspace v-if="processRoutes" ref="child" :key="identity" :search="search" :state="state" :suspended="discardOpen" :request-leave="requestLeave" @navigate="navigate" @dirty-change="dirty=$event" @busy-change="busy=$event"/>
    <SettingsWorkspace v-else-if="settings" ref="child" :key="identity" :show-process-routes="!desktop" :search="search" :state="state" :suspended="discardOpen" :request-leave="requestLeave" @navigate="navigate" @reload-bootstrap="refresh" @dirty-change="dirty=$event" @busy-change="busy=$event"/>
    <Workspace v-else ref="child" :key="identity" page="workshopScheduling" :search="search" :suspended="suspended" :request-leave="requestLeave" @navigate="go" @dirty-change="dirty=$event" @busy-change="busy=$event"/>
   </template>
  </main>
  <div class="ps-toasts" aria-label="操作反馈"><div v-for="notice in notices" :key="notice.id" :role="notice.tone==='error'?'alert':'status'" :class="'ps-toast ps-toast-'+notice.tone"><span>{{notice.message}}</span><button class="pm-icon-button" aria-label="关闭提示" @click="toast.dismiss(notice.id)"><X :size="16"/></button></div></div>
  <UnsavedChangesDialog :open="discardOpen" fallback-focus-selector=".platform-sidebar-item.active" @cancel="discardOpen=false;pendingAction=null" @confirm="discard"/>
 </div>
</template>
