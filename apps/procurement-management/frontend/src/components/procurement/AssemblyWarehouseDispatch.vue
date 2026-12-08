<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { computed, ref, watch } from 'vue';
import BusinessDialog from './BusinessDialog.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { createWorkshopGateway } from '../../data/workshop-gateway.js';
import { useProcurementToast } from '../../composables/useProcurementToast.js';

const props = defineProps({ sheet:Object, writable:Boolean, disabled:Boolean, reason:String, suspended:Boolean });
const emit = defineEmits(['reload', 'busy-change', 'covered-change']);
const gateway = createWorkshopGateway(), toast = useProcurementToast();
const command = ref(null), busy = ref(false), error = ref('');
const dispatch = computed(() => props.sheet.warehouseDispatch);
const unavailable = computed(() => !props.writable || props.disabled || busy.value || !dispatch.value?.canDispatch);
const reason = computed(() => !props.writable ? props.reason : props.disabled || busy.value ? '正在办理操作，请稍候再试。' : dispatch.value?.blockedReason);
const labels = { pending_send:'等待仓储同步', ready:'仓储可办理', blocked:'仓储同步失败', partial_receipt:'部分收货', received:'已完成入库' };
watch(busy, value => emit('busy-change', value), { flush:'sync' });
watch(() => Boolean(command.value), value => emit('covered-change', value), { flush:'sync' });
function open() {
  if (unavailable.value) return;
  error.value = '';
  command.value = { operationId:crypto.randomUUID(), expectedVersion:props.sheet.version };
}
function close() { if (!busy.value) command.value = null; }
async function submit() {
  if (busy.value || !command.value) return;
  busy.value = true; error.value = '';
  try {
    await gateway.send(`assembly/sheets/${props.sheet.id}/warehouse-dispatch`, command.value);
    command.value = null;
    toast.success('生产来源已下推，等待仓储同步。');
    emit('reload');
  } catch (cause) { error.value = cause.message || '下推失败，请重试。'; }
  finally { busy.value = false; }
}
</script>

<template>
  <section class="pm-assembly-warehouse" aria-label="装配入库协同">
    <div class="pm-toolbar">
      <ProcurementDisabledHint :disabled="unavailable" :reason="reason">
        <button class="pm-button pm-small" type="button" :disabled="unavailable" @click="open">下推仓库</button>
      </ProcurementDisabledHint>
      <span v-if="dispatch?.eligibleCount" class="pm-muted">{{dispatch.eligibleCount}} 项明细可下推</span>
    </div>
    <div v-for="line in dispatch?.lines || []" :key="line.lineId" class="pm-assembly-receipt-line">
      <span>{{line.itemName}} · {{ formatDecimal(line.quantity) }} {{line.unit}}</span>
      <template v-if="line.status!=='not_published'">
        <span>{{labels[line.status] || line.status}}</span>
        <span>已收货 {{ formatDecimal(line.registeredQuantity) }} / 实际入库 {{ formatDecimal(line.postedQuantity) }} {{line.unit}}</span>
        <span v-if="line.error" class="pm-inline-warning" role="alert">{{line.error}}</span>
      </template>
      <span v-else class="pm-muted">{{line.blockedReason || '尚未下推'}}</span>
    </div>
  </section>
  <BusinessDialog v-if="command" open title="下推生产入库" :subtitle="sheet.number" :busy="busy" :suspended="suspended" @close="close">
    <div class="pm-dialog-body">
      <p>将 {{dispatch.eligibleCount}} 项装配明细下推至当前账套绑定的仓储公司，仓储可按实际数量分批办理生产入库。</p>
      <p class="pm-muted">下推不增加完成量；仓储上架过账后更新装配及入库进度。已下推的明细由仓储办理，不再进行车间报工或交接。</p>
      <p v-if="error" class="pm-inline-warning" role="alert">{{error}}</p>
    </div>
    <footer class="pm-dialog-footer">
      <ProcurementDisabledHint  :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button class="pm-button" type="button" :disabled="busy" @click="close">取消</button></ProcurementDisabledHint>
      <ProcurementDisabledHint  :disabled="busy" reason="正在办理或读取数据，请稍候再操作。"><button data-validation-submit class="pm-button pm-primary" type="button" :disabled="busy" @click="submit">{{busy?'正在下推…':'确认下推'}}</button></ProcurementDisabledHint>
    </footer>
  </BusinessDialog>
</template>

<style scoped>
.pm-assembly-warehouse { grid-column:1 / -1; min-width:0; }
.pm-assembly-warehouse .pm-toolbar { margin:0; padding:0; border:0; background:transparent; }
.pm-assembly-receipt-line { display:flex; flex-wrap:wrap; gap:4px 12px; padding-top:4px; font-size:12px; overflow-wrap:anywhere; }
</style>
