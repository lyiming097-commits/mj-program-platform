<script setup>
import { computed, inject, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue';
import ProductionTaskSheets from '../workshops/ProductionTaskSheets.vue';
import {createWorkshopGateway} from '../../data/workshop-gateway.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { canUseBusiness } from '../../domain/access.js';
import { productionIssueBusyKey } from '../../composables/production-issue-busy.js';

const props = defineProps({
  embedded: Boolean, task: Object, state: Object, detail: Object, part: Object, initialWorkshop: String, routeSearch: String,
  writable: Boolean, suspended: Boolean, requestLeave: Function, batch: Boolean, legacyScope: Boolean,
});
const emit = defineEmits(['close', 'dirty-change', 'busy-change', 'covered-change', 'navigate', 'issued', 'dispatch-change', 'document-change']);
const receivingWorkshops=ref([]),directoryError=ref('');
async function loadDirectory(){directoryError.value='';try{receivingWorkshops.value=(await createWorkshopGateway().read('production-task-sheets/directory')).item.items.filter(row=>['sheet','wood'].includes(row.code));}catch(e){directoryError.value=e.message;}}
onMounted(loadDirectory);
const sheets = ref(null), marker = ref(null), localWorkshop = ref(props.initialWorkshop || (props.batch ? '' : 'sheet')), sheetId = ref(null);
const routed = computed(() => props.routeSearch !== undefined);
const workshop = computed(() => routed.value ? new URLSearchParams(props.routeSearch).get('productionWorkshop') || props.initialWorkshop || (props.batch ? '' : 'sheet') : localWorkshop.value);
const dirty = ref(false), busy = ref(false), sheetCovered = ref(false);
const pageBusy = inject(productionIssueBusyKey, null);
const search = computed(() => {
  if (routed.value) return props.routeSearch;
  const params = new URLSearchParams({ productionOrder: props.task.id });
  params.set('productionLineIds', (props.part.execution?.productionLineIds || []).join(','));
  if (props.batch) params.set('productionScope', props.legacyScope ? 'workshop' : 'selection');
  if (workshop.value) params.set('productionWorkshop', workshop.value);
  if (sheetId.value) params.set('productionSheet', sheetId.value);
  return params.toString();
});
const canEdit = computed(() => props.writable && !props.detail.taskFlow.archive?.archivedAt
  && props.detail.taskFlow.archive?.status !== 'completed'
  && canUseBusiness(props.state)&&receivingWorkshops.value.some(row=>row.code===workshop.value));
const people = computed(() => props.state.server.people.employees || []);
const canIssue = computed(() => canEdit.value && canUseBusiness(props.state));

function discard() { sheets.value?.discard(); dirty.value = false; }
defineExpose({ discard });
function guard(action, options = {}) {
  if (busy.value) return;
  if (props.requestLeave) props.requestLeave(action, { dirty: dirty.value, discard, ...options });
  else action();
}
function select(patch) {
  if (patch.productionOrder === null) { emit('close'); return; }
  if (routed.value) { emit('navigate', patch); return; }
  if ('productionSheet' in patch) sheetId.value = patch.productionSheet;
}
function selectWorkshop(event) {
  const value = event.target.value;
  event.target.value = workshop.value;
  guard(() => {
    if (routed.value) emit('navigate', { productionWorkshop: value, productionSheet: null });
    else { localWorkshop.value = value; sheetId.value = null; }
  });
}
watch(() => dirty.value || busy.value, value => emit('dirty-change', value), { flush: 'sync' });
watch(() => busy.value, value => { emit('busy-change',value); if (pageBusy) pageBusy.value = value; }, { flush: 'sync' });
watch(()=>sheetCovered.value,value=>emit('covered-change',value),{flush:'sync'});
onBeforeUnmount(() => { emit('busy-change',false);emit('covered-change',false); if (pageBusy) pageBusy.value = false; emit('dirty-change', false); });
watch(marker, async element => {
  if (!element || props.embedded) return;
  await nextTick();
  const root = element.closest('.platform-detail-drawer-root');
  if (!root) return;
  const highest = [...document.querySelectorAll('.pm-dialog-backdrop, .platform-detail-drawer-root')]
    .filter(node => node !== root && node.getClientRects().length)
    .reduce((layer, node) => Math.max(layer, Number.parseInt(getComputedStyle(node).zIndex, 10) || 0), 70);
  root.style.zIndex = String(highest + 1);
}, { flush: 'post' });
</script>

<template>
  <ProductionTaskSheets ref="sheets" :embedded="embedded" :ledger="task.accountId" :workshop="workshop" :search="search"
    :people="people" :can-edit="canEdit" :can-issue="canIssue" :suspended="suspended" :request-leave="guard"
    @covered-change="sheetCovered=$event" @select="select" @dirty-change="dirty=$event" @busy-change="busy=$event" @issued="emit('issued',$event)" @dispatch-change="emit('dispatch-change',$event)" @document-change="emit('document-change',$event)">
    <template #navigation>
      <div ref="marker" class="pm-production-sheet-context">
        <p class="pm-muted pm-production-sheet-origin"><strong>{{ part.name }}</strong><span>{{ part.code }}</span></p>
        <ProcurementDisabledHint region :disabled="busy" reason="正在保存或导出任务单，请稍候再试。">
          <label class="pm-field">接收车间
            <select v-validation-field="{ key: 'workshop', value: workshop }" :value="workshop" aria-label="生产任务单车间" :disabled="busy" @change="selectWorkshop">
              <option v-if="batch" value="" disabled>请选择接收车间</option>
              <option v-for="row in receivingWorkshops" :key="row.code" :value="row.code">{{row.name}}</option>
            </select>
          </label>
        </ProcurementDisabledHint>
        <p v-if="directoryError" class="pm-inline-warning" role="alert">{{directoryError}} <button class="pm-link" type="button" @click="loadDirectory">重试车间目录</button></p>
      </div>
    </template>
  </ProductionTaskSheets>
</template>

<style scoped>
  .pm-production-sheet-context { flex: 1 1 360px; display: flex; align-items: center; flex-wrap: wrap; gap: 6px 12px; min-width: 0; }
.pm-production-sheet-context p { margin: 0; overflow-wrap: anywhere; font-size: 12px; line-height: 20px; }
.pm-production-sheet-origin { flex: 1 1 180px; display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 8px; }
.pm-production-sheet-origin strong { color: var(--mj-text); font-weight: 600; }
.pm-production-sheet-context .pm-field { display: grid; grid-template-columns: auto minmax(100px, 150px); align-items: center; gap: 8px; }
</style>
