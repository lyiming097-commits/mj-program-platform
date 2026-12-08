<script setup>
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Bell, RefreshCw } from '@lucide/vue';
import { useProcurementBusiness } from '../../composables/procurement-business.js';
import { usePendingItems } from '../../composables/usePendingItems.js';
import { pendingIdentity, pendingPosition, pendingPositionKey } from '../../domain/pending-items.js';
import BusinessDialog from './BusinessDialog.vue';
import DataTable from './DataTable.vue';
import WorkbenchPagination from './WorkbenchPagination.vue';
const PendingItemHandler = defineAsyncComponent(() => import('./PendingItemHandler.vue'));
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import '../../styles/procurement.css';
import '../../styles/task-overlays.css';
import '../../styles/floating-pending.css';

const props = defineProps({ identity:String, access:Object, enabled:Boolean, suspended:Boolean, blocked:Boolean, requestLeave:Function });
const emit = defineEmits(['open-change','dirty-change','busy-change']);
const business = useProcurementBusiness();
const state = computed(() => props.access ? {...business.state.value,
  context:{...business.state.value.context,userId:props.access.userId},
  server:{...business.state.value.server,access:props.access}} : business.state.value);
const identity = computed(() => pendingIdentity(state.value, props.identity));
const supported = computed(() => state.value.server?.access?.features?.floatingPendingInbox === true);
const inbox = usePendingItems({identity, enabled:() => props.enabled, supported});
const {open, category, search, result, summary, loading, error} = inbox;
const item = ref(null), button = ref(null);
const viewport = ref(null), preferredPosition = ref(null), dragPosition = ref(null);
const position = computed(() => viewport.value && pendingPosition(
  dragPosition.value ?? preferredPosition.value, viewport.value.width, viewport.value.height,
));
const searchText = ref('');
const tabs = [{id:'all',label:'全部'},{id:'approval',label:'审批'},{id:'finance',label:'财务'},{id:'reminder',label:'催办'}];
const columns = [{key:'typeLabel',label:'类型',width:165},{key:'ledgerName',label:'公司账套',width:150},
  {key:'number',label:'单据编号',width:180},{key:'title',label:'内容',width:250},
  {key:'statusLabel',label:'状态',width:140},{key:'time',label:'时间',width:170}];
const label = computed(() => `待办通知，${summary.value ? `共 ${summary.value.total} 项待办` : '数量尚未获取'}`);
const positionIdentity = computed(() => JSON.stringify([props.identity, state.value.context?.userId, state.value.server?.access?.actorUserId]));
let restoredIdentity = null, drag = null, suppressClick = false, disposed = false;
function clearDrag() {
  drag = null;
  dragPosition.value = null;
}
function updateViewport() {
  const {innerWidth:width, innerHeight:height} = window;
  // A background portal tab can mount its iframe before it has a viewport.
  if (!props.enabled || width <= 0 || height <= 0) {
    viewport.value = null;
    clearDrag();
    return;
  }
  if (restoredIdentity !== positionIdentity.value) {
    restoredIdentity = positionIdentity.value;
    try { preferredPosition.value = JSON.parse(localStorage.getItem(pendingPositionKey(restoredIdentity))); }
    catch { preferredPosition.value = null; }
  }
  viewport.value = {width,height};
}
function savePosition(value) {
  preferredPosition.value = value;
  try {
    const key = pendingPositionKey(positionIdentity.value);
    if (value) localStorage.setItem(key, JSON.stringify(value));
    else localStorage.removeItem(key);
  } catch { /* Browser storage may be unavailable. */ }
}
function resetPosition() { savePosition(null); }
function startDrag(event) {
  if (event.button !== 0 || open.value || props.blocked || !position.value || drag) return;
  suppressClick = false;
  drag = {id:event.pointerId, x:event.clientX, y:event.clientY, start:{...position.value}, moved:false};
  button.value.setPointerCapture(event.pointerId);
}
function moveDrag(event) {
  if (!drag || event.pointerId !== drag.id) return;
  const dx = event.clientX-drag.x, dy = event.clientY-drag.y;
  if (Math.hypot(dx,dy)>5) drag.moved = true;
  if (drag.moved) dragPosition.value = {x:drag.start.x+dx,y:drag.start.y+dy};
}
function endDrag(event) {
  if (!drag || event.pointerId !== drag.id) return;
  const next = position.value;
  suppressClick = drag.moved;
  if (event.type === 'pointerup' && drag.moved && next && (next.x !== drag.start.x || next.y !== drag.start.y)) savePosition(next);
  clearDrag();
}
function click() {
  if (suppressClick) { suppressClick = false; return; }
  if (!props.blocked) open.value = true;
}
function keydown(event) {
  const directions = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
  if (directions[event.key] && position.value && !drag) {
    event.preventDefault();
    const [x,y] = directions[event.key], step = event.shiftKey ? 32 : 8;
    const current = position.value;
    const next = pendingPosition({x:current.x+x*step,y:current.y+y*step}, viewport.value.width, viewport.value.height);
    if (next.x !== current.x || next.y !== current.y) savePosition(next);
  }
  if (event.key === 'Home') {event.preventDefault();resetPosition();}
}
function close() { props.requestLeave(() => {open.value=false;item.value=null;}); }
function handle(row) { if (!loading.value) item.value = row; }
function discard() { item.value = null; open.value = false; }
watch(open, value => emit('open-change', value), {flush:'sync'});
watch(identity, () => {item.value=null;searchText.value='';emit('dirty-change',false);emit('busy-change',false);});
watch([positionIdentity, () => props.enabled], () => {
  clearDrag();
  suppressClick = false;
  updateViewport();
});
watch(item, (value,previous) => { if (!value && previous) void nextTick(() => {
  if (!disposed) (document.querySelector(`[data-pending-id="${CSS.escape(previous.id)}"]`)
    || document.querySelector('.pm-pending-dialog .pm-dialog-header button'))?.focus();
}); });
onMounted(() => {
  window.addEventListener('resize',updateViewport);
  updateViewport();
});
onBeforeUnmount(() => {disposed=true;window.removeEventListener('resize',updateViewport);emit('open-change',false);});
defineExpose({discard});
</script>
<template>
  <ProcurementDisabledHint v-if="enabled && position" :disabled="blocked" reason="正在保存或确认离开，请完成后再打开待办。"><button ref="button" type="button" class="pm-pending-float" :style="{left:position.x+'px',top:position.y+'px'}" :aria-label="label" aria-haspopup="dialog" :aria-expanded="open" aria-describedby="pm-pending-move-help" :title="error ? '待办读取失败，点击重试' : '待办通知（方向键移动，Home 恢复位置）'" :disabled="blocked" @pointerdown="startDrag" @pointermove="moveDrag" @pointerup="endDrag" @pointercancel="endDrag" @lostpointercapture="endDrag" @click="click" @keydown="keydown">
    <Bell :size="22" aria-hidden="true"/><span v-if="summary?.total" class="pm-pending-badge" aria-hidden="true">{{summary.total>99?'99+':summary.total}}</span><span v-if="error" class="pm-pending-failure" aria-hidden="true">!</span>
  </button></ProcurementDisabledHint>
  <span id="pm-pending-move-help" class="sr-only">可拖动调整位置，或使用方向键移动，Home 键恢复默认位置。</span>
  <BusinessDialog :open="open" title="待办通知" subtitle="全部授权公司账套 · 查看不会减少待办数量" wide panel-class="pm-pending-dialog" :suspended="suspended||Boolean(item)" @close="close">
    <template v-if="!supported"><div class="pm-dialog-body"><p role="alert">全局待办需要配套后端更新，请更新后重试。</p></div></template>
    <template v-else>
      <div class="pm-pending-toolbar"><div class="pm-home-tabs" role="group" aria-label="待办类别"><button v-for="tab in tabs" :key="tab.id" type="button" :class="{active:category===tab.id}" :aria-pressed="category===tab.id" @click="category=tab.id">{{tab.label}}<span>{{summary ? tab.id==='all'?summary.total:summary.counts[tab.id] : '—'}}</span></button></div>
        <form role="search" class="pm-pending-search" @submit.prevent="search=searchText"><input v-model="searchText" aria-label="搜索待办" placeholder="搜索单据、内容、公司账套" type="search"/><button class="pm-button" type="submit">搜索</button></form><ProcurementDisabledHint :disabled="loading" reason="正在刷新待办，请稍候。"><button class="pm-button" type="button" :disabled="loading" @click="inbox.refresh({force:true})"><RefreshCw :size="15"/>刷新待办</button></ProcurementDisabledHint>
      </div>
      <p v-if="error" role="alert" class="pm-form-error">{{error}} <button class="pm-link-button" type="button" @click="inbox.refresh({force:true})">重试读取</button></p>
      <p v-if="loading" role="status" class="pm-pending-loading">正在刷新待办…</p>
      <DataTable class="pm-pending-table" :columns="columns" :rows="result?.items||[]" :loading="loading&&!result" label="待办事项" action-label="办理" @open="handle"><template #cell="{row,column,value}"><ProcurementDisabledHint v-if="column.key==='number'" :disabled="loading" reason="正在刷新待办，请稍候。"><button :data-pending-id="row.id" type="button" class="pm-cell-link" :disabled="loading" @click="handle(row)">{{value}}</button></ProcurementDisabledHint><time v-else-if="column.key==='time'" :datetime="value">{{new Date(value).toLocaleString('zh-CN',{hour12:false})}}</time><span v-else :title="value">{{value||'—'}}</span></template><template #action="{row}"><ProcurementDisabledHint :disabled="loading" reason="正在刷新待办，请稍候。"><button type="button" class="pm-link-button" :aria-label="`办理 ${row.number}`" :disabled="loading" @click="handle(row)">办理</button></ProcurementDisabledHint></template></DataTable>
      <WorkbenchPagination :result="result" :loading="loading" @change="inbox.change"/>
    </template>
    <footer class="pm-dialog-footer"><button type="button" class="pm-button" @click="resetPosition">恢复默认位置</button><button type="button" class="pm-button" @click="close">关闭</button></footer>
  </BusinessDialog>
  <PendingItemHandler v-if="item" :key="`${identity}:${item.id}`" :item="item" :identity="identity" :suspended="suspended" :request-leave="requestLeave" @close="item=null;inbox.refresh({force:true})" @dirty-change="emit('dirty-change',$event)" @busy-change="emit('busy-change',$event)"/>
</template>
