<script setup>
import {zeroCostDescriptor,zeroCostLines,recordCostLines,confirmationSnapshot} from '@/data/inventoryCosts.js';
import WarehouseUnitCost from '@/components/common/WarehouseUnitCost.vue';
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import WarehouseRequiredHint from "@/components/common/WarehouseRequiredHint.vue";
import { provideRequiredFields } from "@/composables/useRequiredFields.js";
import { quantityUnits } from "@/utils/quantities.js";
import WarehouseTime from "@/components/common/WarehouseTime.vue";
import { computed, reactive, ref, watch } from "vue";
import { ClipboardCheck, X } from "@lucide/vue";
import WarehouseDetailDrawer from "@/components/common/WarehouseDetailDrawer.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import WarehouseStatusBadge from "@/components/common/WarehouseStatusBadge.vue";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { formatNumber } from "@/utils/formatters.js";
import { useWarehouseToast } from "@/composables/useWarehouseToast.js";
import { useWarehouseConfirm } from "@/composables/useWarehouseConfirm.js";

const props = defineProps({ id: { type: String, default: "" }, suspended: Boolean, embedded: Boolean });
const emit = defineEmits(["close", "saved", "dirty-change", "busy-change", "modal-change"]);
const { state, actions } = useWarehouseStore();
const feedback = useWarehouseToast();
const confirmation = useWarehouseConfirm();
const record = computed(() => state.counts.find(row => row.id === props.id));
const requiredFields = provideRequiredFields(() => state.meta.companyId==='all'||record.value?.status!=='盘点中');
const quantities = reactive({});
const snapshot = ref("{}");
const busy = ref(false);
const discard = ref(false);
const error = ref("");
const dirty = computed(() => Boolean(record.value) && JSON.stringify(quantities) !== snapshot.value);
const inputError = computed(() => {
  if(record.value?.status!=='盘点中')return '';
  for(const line of record.value.items){
    const value=quantities[line.lineId];
    if(!String(value??'').trim())return `请填写 ${line.code} 的实盘数量（无库存填 0）`;
    try {if(quantityUnits(value)<0n)return `${line.code} 实盘数量不能为负数`;}
    catch {return `${line.code} 实盘数量须为最多六位小数的有效数值`;}
  }
  return '';
});
const scopeReason=computed(()=>state.meta.companyId==='all'?'全部公司仅供查看，请先选择具体公司':busy.value?'正在处理盘点任务，请稍候':state.refreshRequired?'操作已成功，但数据刷新失败，请重新加载后继续':'');
const saveReason=computed(()=>scopeReason.value||inputError.value||(!dirty.value?'当前没有待保存的修改':''));
const advanceReason=computed(()=>scopeReason.value||inputError.value||(record.value?.status==='盘点中'&&dirty.value?'请先保存实盘数量，再完成盘点':''));
const detailContainerProps = computed(() => props.embedded ? {} : { open: Boolean(record.value), suspended: busy.value || discard.value || props.suspended, labelledBy: "warehouse-count-title" });

watch(record, row => {
  if (dirty.value && !busy.value) return;
  Object.keys(quantities).forEach(key => delete quantities[key]);
  for (const line of row?.items || []) quantities[line.lineId] = line.counted ?? "";
  snapshot.value = JSON.stringify(quantities);
  error.value = "";
}, { immediate: true });
watch(dirty, value => emit("dirty-change", value));
watch(discard, value => emit("modal-change", value), { flush: "sync" });

function close() {
  if (busy.value) { feedback.info("正在处理盘点任务，请稍后再关闭"); return; }
  if (dirty.value) discard.value = true;
  else emit("close");
}
function discardAndClose() {
  discard.value = false;
  snapshot.value = JSON.stringify(quantities);
  emit("dirty-change", false);
  emit("close");
}
async function run(save = false) {
  if (busy.value) { feedback.info("正在处理盘点任务，请稍后再试"); return; }
  if (state.meta.companyId === "all") { feedback.warning("全部公司仅供查看，请先选择具体公司再办理盘点"); return; }
  if (!record.value) { feedback.warning("盘点任务已不存在或已刷新，请重新打开"); return; }
  const reason=save?saveReason.value:advanceReason.value;
  if(reason){error.value=reason;feedback.warning(reason);return;}
  const costLines=!save && record.value.status==="盘点中" ? recordCostLines(record.value,"count") : [];
  const confirmedSnapshot=confirmationSnapshot(state.meta.companyId,costLines);
  if (!(await confirmation.request(zeroCostDescriptor({
    title: save ? "确认保存实盘数量吗？" : (record.value.status === "待开始" ? "确认开始盘点吗？" : "确认完成盘点吗？"),
    message: save ? "确认后将保存当前实盘数量，盘点任务仍可继续编辑。" : "确认后将推进盘点任务状态并记录本次操作。",
    tone: save ? "primary" : "danger",
    confirmText: save ? "确认保存" : (record.value.status === "待开始" ? "确认开始" : "确认完成"),
    summary: [{ label: "盘点单", value: record.value.number || record.value.id }, { label: "当前状态", value: record.value.status }],
  },costLines)))) return;
  if(confirmedSnapshot!==confirmationSnapshot(state.meta.companyId,costLines.length?recordCostLines(record.value,"count"):costLines)){
    feedback.warning("公司、盘点或成本明细已变化，请重新核对确认");confirmation.release();return;
  }
  busy.value = true;
  error.value = "";
  emit("busy-change", true);
  try {
    const result = save
      ? await actions.saveCountedQuantity(record.value.id, record.value.items.map(line => ({ id: line.lineId, countedQuantity: quantities[line.lineId] })))
      : await actions.advanceCount(record.value.id,{zeroCostConfirmed:zeroCostLines(costLines).length>0});
    if (!result.ok) error.value = result.message;
    else { snapshot.value = JSON.stringify(quantities); emit("dirty-change", false); emit("saved", result); }
  } catch (reason) {
    error.value = reason.message || "盘点操作失败";
  } finally {
    busy.value = false;
    emit("busy-change", false);
    confirmation.release();
  }
}
defineExpose({ requestClose: close, discardPendingChanges: discardAndClose });
</script>

<template>
  <component :is="embedded ? 'div' : WarehouseDetailDrawer" :class="{ 'wm-embedded-detail-shell': embedded }" v-bind="detailContainerProps" @close="close">
    <header v-if="!embedded" class="wm-drawer-header"><span class="wm-drawer-icon"><ClipboardCheck class="h-5 w-5" /></span><div><h2 id="warehouse-count-title">盘点任务详情</h2><p>{{ record?.number }} · {{ record?.companyName }} · {{ record?.warehouse }}</p></div><WarehouseStatusBadge v-if="record" :status="record.status" /><WarehouseDisabledHint  :disabled="busy" :reason="'正在处理当前操作，请稍候'" label="关闭详情"><button class="wm-icon-button" type="button" aria-label="关闭详情" :disabled="busy" @click="close"><X class="h-4 w-4" /></button></WarehouseDisabledHint></header>
    <div v-if="record" class="wm-drawer-body"><WarehouseRequiredHint :visible="requiredFields.hasRequired.value" />
      <p v-if="error" class="wm-form-error" role="alert">{{ error }}</p>
      <section class="wm-drawer-section"><h3>基本信息</h3><dl class="wm-detail-grid"><div><dt>盘点范围</dt><dd>{{ record.scope }}</dd></div><div><dt>计划日期</dt><dd><WarehouseTime :value="record.planDate" precision="date" /></dd></div><div><dt>负责人</dt><dd>{{ record.owner }}</dd></div><div><dt>差异数量</dt><dd>{{ formatNumber(record.difference) }}</dd></div></dl></section>
      <section class="wm-drawer-section"><h3>盘点明细</h3><div class="wm-detail-lines"><div v-for="line in record.items" :key="line.lineId"><strong>{{ line.code }} · {{ line.name }}</strong><WarehouseUnitCost :model-value="line.unitCost" :line="line" readonly source="沿用原批次成本，盘盈不重估" /><span>{{ line.location }} · {{ line.batch }} · 账面 {{ formatNumber(line.book) }} {{ line.unit }}</span><label v-if="record.status === '盘点中'" class="wm-form-field"><WarehouseFieldLabel required>实盘数量</WarehouseFieldLabel><WarehouseDisabledHint  :disabled="busy || state.meta.companyId==='all'" :reason="(busy ? ('正在处理当前操作，请稍候') : ('全部公司仅供查看，请先选择具体公司'))" :label="`${line.code} 实盘数量`"><input aria-required="true" v-model="quantities[line.lineId]" :disabled="busy || state.meta.companyId==='all'" type="number" min="0" step="any" :aria-label="`${line.code} 实盘数量`" /></WarehouseDisabledHint></label><span v-else>实盘 {{ line.counted === null ? '未登记' : formatNumber(line.counted) }} · 差异 {{ formatNumber(line.differenceQuantity) }}</span></div></div></section>
      <section v-if="record.records?.length" class="wm-drawer-section"><h3>处理记录</h3><ol class="wm-history-list"><li v-for="entry in record.records" :key="entry.id"><strong>{{ entry.text }}</strong><span><WarehouseTime :value="entry.time" precision="second" /> · {{ entry.by }}</span></li></ol></section>
    </div>
    <footer v-if="record" class="wm-drawer-footer"><WarehouseDisabledHint v-if="record.status === '盘点中'" :disabled="Boolean(saveReason)" :reason="saveReason"><button  class="wm-secondary-button" type="button" :disabled="Boolean(saveReason)" @click="run(true)">保存实盘数量</button></WarehouseDisabledHint><WarehouseDisabledHint v-if="record.status !== '已完成'" :disabled="Boolean(advanceReason)" :reason="advanceReason"><button  class="wm-primary-button" type="button" :disabled="Boolean(advanceReason)" @click="run()">{{ record.status === '待开始' ? '开始盘点' : '完成盘点' }}</button></WarehouseDisabledHint></footer>
  </component>
  <UnsavedChangesDialog :open="discard" @cancel="discard = false" @confirm="discardAndClose" />
</template>

<style scoped>
.wm-form-field input {
  width: 100%;
  min-height: 36px;
  border: 1px solid var(--mj-border-strong);
  border-radius: 7px;
  background: var(--mj-surface);
  padding: 0 9px;
  color: var(--mj-text);
  font-size: 13px;
}
.wm-form-field input:focus {
  border-color: var(--mj-focus-border);
  outline: 0;
  box-shadow: var(--mj-focus-ring);
}
</style>
