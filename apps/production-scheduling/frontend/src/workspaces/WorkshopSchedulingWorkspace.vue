<script setup>
import {computed,ref,onBeforeUnmount,defineAsyncComponent} from 'vue';
import LegacyWorkshopSchedulingWorkspace from './LegacyWorkshopSchedulingWorkspace.vue';
import ProcurementLoadingState from '../components/common/ProcurementLoadingState.vue';
import {useProcurementBusiness} from '../composables/procurement-business.js';
const APS=defineAsyncComponent({
 loader:()=>import('../components/workshops/aps/APSWorkspace.vue'),
 loadingComponent:ProcurementLoadingState,
 delay:0,
});
const props=defineProps({page:String,search:String,suspended:Boolean,requestLeave:Function});
const emit=defineEmits(['navigate','dirty-change','busy-change']);
const views={legacy:'原有排单',tasks:'任务列表',gantt:'甘特排程',resources:'部门资源',allocation:'资源调配',capacity:'产能负荷',plans:'排程方案',exceptions:'生产异常'};
const params=computed(()=>new URLSearchParams(props.search));
const procurementEmbedded=window.parent!==window&&new URLSearchParams(location.search).get('embed')==='procurement';
const view=computed(()=>procurementEmbedded?(params.value.get('apsView')==='gantt'?'gantt':'tasks'):Object.hasOwn(views,params.value.get('apsView'))?params.value.get('apsView'):'legacy');
const media=window.matchMedia('(min-width:768px)'),desktop=ref(media.matches),child=ref(null);
const resize=()=>desktop.value=media.matches;media.addEventListener('change',resize);
const {state}=useProcurementBusiness();
const identity=computed(()=>[state.value.context.userId,state.value.server.access?.roles?.join(','),state.value.server.session?.actorUserId].join(':'));
function select(id){const p=new URLSearchParams(props.search);id==='legacy'?p.delete('apsView'):p.set('apsView',id);const go=()=>emit('navigate',`/production-scheduling/workshop-scheduling/${p.size?'?'+p:''}`);props.requestLeave?props.requestLeave(go):go();}
onBeforeUnmount(()=>media.removeEventListener('change',resize));
defineExpose({discard:()=>child.value?.discard()});
</script>
<template>
 <div class="ws-view-shell">
  <div class="ws-view-content">
   <LegacyWorkshopSchedulingWorkspace v-if="(!desktop&&!procurementEmbedded)||view==='legacy'" ref="child" v-bind="props" @navigate="(...args)=>emit('navigate',...args)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/>
   <APS v-else :key="identity" ref="child" :view="view" :search="search" :suspended="suspended" :request-leave="requestLeave" @navigate="emit('navigate',$event)" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/>
  </div>
 </div>
</template>
<style scoped>
.ws-view-shell{display:flex;flex-direction:column;gap:var(--ws-view-gap,12px);min-width:0;min-height:0;height:100%;flex:1;overflow:hidden}.ws-view-nav{display:flex;flex-wrap:wrap;gap:5px;flex:none;padding:6px;background:var(--mj-surface,#fff);border:1px solid var(--mj-border,#e2e8f0);border-radius:10px}.ws-view-nav .pm-button{min-height:32px;border-color:transparent;background:transparent;padding-inline:12px}.ws-view-nav .pm-button.ws-view-selected{background:var(--mj-text,#0f172a);color:var(--mj-surface,#fff);border-color:var(--mj-text,#0f172a)}
.ws-view-content{display:flex;flex-direction:column;flex:1;min-height:0;min-width:0;overflow:hidden}.ws-view-content>:deep(*){min-height:0;min-width:0;flex:1}
@media(max-width:767px){.ws-view-shell{gap:8px}}
.ws-view-nav .pm-button.ws-view-selected:hover:enabled{background:var(--mj-text,#0f172a);color:var(--mj-surface,#fff);border-color:var(--mj-text,#0f172a)}
</style>
