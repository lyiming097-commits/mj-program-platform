<script setup>
import WarehouseFieldLabel from "@/components/common/WarehouseFieldLabel.vue";
import WarehouseDisabledHint from "@/components/common/WarehouseDisabledHint.vue";
import { computed, reactive, ref, watch } from "vue";
import WarehouseDialog from "@/components/common/WarehouseDialog.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";
import { useDraftTransition } from "@/composables/useDraftTransition.js";
import { useBatchSubmission } from "@/composables/useBatchSubmission.js";
import { useWarehouseStore } from "@/data/warehouseStore.js";
import { qualityEligibility, rejectedQuantity } from "@/data/batchReceiving.js";
import { qualityBatchErrors } from '@/data/batchInboundRecords.js';
import BatchResult from './batch/BatchResult.vue';
const props = defineProps({ record: Object, records: { type: Array, default: () => [] }, suspended: Boolean });
const emit = defineEmits(["close", "saved", "dirty-change", "busy-change", "open-record"]);
const { state, actions } = useWarehouseStore();
const batch = props.records.length > 0;
// Capture once: snapshot refreshes must not erase a working draft or its version.
const receipts = JSON.parse(JSON.stringify(batch ? props.records : props.record ? [props.record] : []));
const created=ref([]);
const attempted=ref(false);
const draft = reactive({ confirmed:{}, note: props.record?.qualityNote || "", lines: receipts.flatMap(receipt => receipt.items.map(line => ({ ...line, receiptId: receipt.id,
  actualQuantity: String(line.actualQuantity ?? line.quantity), registeredQuantity: line.registeredQuantity ?? line.quantity,
  acceptedQuantity: String(receipt.qualityChecked ? line.acceptedQuantity : (line.actualQuantity ?? line.quantity)), note: line.qualityNote || "" }))) });
const snapshot = ref(JSON.stringify(draft)), confirmOpen = ref(false);
const { busy, committed, uncertain, leaveBlocked, error, submit: run } = useBatchSubmission();
const dirty = computed(() => uncertain.value || (!committed.value && JSON.stringify(draft) !== snapshot.value));
const transition = useDraftTransition({ dirty, busy: leaveBlocked, confirmOpen });
const disabledReason = computed(() => {
  for (const receipt of receipts) {
    const current = state.inbound.find(row => row.id === receipt.id);
    const eligibility = qualityEligibility(state, current, { batch, version: receipt.version });
    if (!eligibility.canWork) return `${receipt.number}：${eligibility.disabledReason}`;
  }
  return receipts.length ? "" : "没有可质检记录";
});
const rejected = line => { try { return rejectedQuantity(line); } catch { return "—"; } };
const errors=computed(()=>attempted.value&&!committed.value?qualityBatchErrors(state,receipts,draft,{batch}):[]);
watch(dirty, value => emit("dirty-change", value));
watch(leaveBlocked, value => emit("busy-change", value), { flush: "sync" });
function closeNow() { snapshot.value = JSON.stringify(draft); emit("dirty-change", false); emit("close"); }
function close() { if(uncertain.value)error.value='请求结果尚未确认，请原样重试核对后再关闭'; transition.request(closeNow); }
async function submit() {
  attempted.value=true;
  const result = await run(() => {
    if(qualityBatchErrors(state,receipts,draft,{batch}).length)throw new Error('请修正以下单据或明细');
    const rows=receipts.map(receipt => ({ id: receipt.backendId || receipt.id, key: globalThis.crypto.randomUUID(), version: receipt.version, note: draft.note,
      lines: draft.lines.filter(line => line.receiptId === receipt.id).map(line => ({ id: line.id, actualQuantity: line.actualQuantity, acceptedQuantity: line.acceptedQuantity, rejectedQuantity: rejectedQuantity(line), note: line.note.trim() })) }));
    return batch?{key:crypto.randomUUID(),receipts:rows}:rows;
  }, payload => batch ? actions.inspectReceipts(payload) : actions.inspectReceipt(receipts[0].id, payload[0]));
  if (!result?.ok) return;
  created.value=result.records||[];
  emit("dirty-change", false); emit("saved", result);
  if (!batch&&!result.refreshRequired) emit("close");
}
defineExpose({ discardPendingChanges: () => { if(leaveBlocked.value)return; transition.cancel(); closeNow(); } });
</script>
<template>
  <WarehouseDialog :requirements-readonly="committed" :validation-message="uncertain || committed ? '' : qualityBatchErrors(state,receipts,draft,{batch})[0]?.message || ''" :open="true" :title="batch ? '批量收货质检' : '收货质检'" :subtitle="receipts.map(row => row.number).join('、')" :busy="busy" :suspended="suspended || confirmOpen" :confirm-disabled="committed || (!uncertain && Boolean(disabledReason))" :confirm-disabled-reason="committed ? '本次操作已成功，请勿重复提交' : disabledReason" confirm-text="保存质检结果" :confirmation="{ title: '确认保存质检结果吗？', message: '确认后将保存本次实收、合格和不合格数量，并推进收货处理阶段。', confirmText: '确认保存质检' }" wide movement @close="close" @confirm="submit">
    <p class="wm-detail-note">逐项填写合格数量，不合格数量自动计算，有不合格品时必填原因。保存质检不增加库存。</p>
    <p v-if="error || (!committed && disabledReason)" class="wm-form-error" role="alert">{{ error || disabledReason }}</p>
    <ul v-if="errors.length" class="wm-form-error" role="alert"><li v-for="(row,index) in errors" :key="index">{{ row.message }}</li></ul>
    <p v-if="uncertain" role="status">请求结果尚未确认，草稿已锁定。再次提交将使用同一令牌核对结果。</p>
    <BatchResult v-if="batch&&committed" :records="created" next="合格品上架分配；不合格品退货" @open-record="$emit('open-record',{kind:'inbound',record:$event})" />
    <WarehouseDisabledHint v-else :disabled="busy || uncertain || committed" :reason="(busy || uncertain ? ((busy ? ('正在处理当前操作，请稍候') : ('提交结果尚未确认，请保留当前内容并使用原请求重试核对'))) : ('本次操作已成功，请勿重复提交；数据未刷新时请重新加载'))" region><fieldset  :disabled="busy || uncertain || committed" class="wm-batch-fields">
      <section v-for="receipt in receipts" :key="receipt.id" class="wm-movement-form-card">
        <header><h3>{{ receipt.number }} · 来源 {{ receipt.source }} · {{ receipt.party }}</h3></header>
        <div class="wm-movement-flow-table"><table><thead><tr><th>物料代码 / 名称</th><th>规格 / 单位</th><th>登记数量</th><th><WarehouseFieldLabel :required="!batch">实收数量</WarehouseFieldLabel></th><th><WarehouseFieldLabel required>合格数量</WarehouseFieldLabel></th><th>不合格数量</th><th>不合格原因</th></tr></thead>
          <tbody><tr v-for="line in draft.lines.filter(row => row.receiptId === receipt.id)" :key="line.id"><td>{{ line.code }} · {{ line.name }}</td><td>{{ line.spec || '—' }} / {{ line.unit || '未标注单位' }}</td><td>{{ line.registeredQuantity }}</td>
            <td><span v-if="batch">{{ line.actualQuantity }}</span><input v-else v-model="line.actualQuantity" type="text" inputmode="decimal" :aria-label="`${line.code} 实收数量`" required /></td>
            <td><input v-model="line.acceptedQuantity" type="text" inputmode="decimal" :aria-label="`${line.code} 合格数量`" required @input="draft.confirmed[receipt.id]=false" /></td>
            <td><output :aria-label="`${line.code} 不合格数量`">{{ rejected(line) }}</output></td><td><WarehouseFieldLabel v-if="Number(rejected(line)) > 0" required>不合格原因</WarehouseFieldLabel><input v-model="line.note" :aria-label="`${line.code} 不合格原因`" :required="Number(rejected(line)) > 0" placeholder="有不合格数量时必填" @input="draft.confirmed[receipt.id]=false" /></td>
          </tr></tbody></table></div>
        <label v-if="batch" class="wm-batch-confirm"><input aria-required="true" v-model="draft.confirmed[receipt.id]" type="checkbox" :aria-label="`${receipt.number} 已核对质检结果`" /><WarehouseFieldLabel required>已核对本单实收、合格数量和不合格原因</WarehouseFieldLabel></label>
      </section>
      <section class="wm-movement-form-card"><header><h3>质检说明</h3></header><label class="wm-form-field"><span>质检说明</span><textarea v-model="draft.note" /></label></section>
    </fieldset></WarehouseDisabledHint>
    <template v-if="batch&&committed" #footer><button type="button" class="wm-primary-button" @click="close">返回入库列表</button></template>
  </WarehouseDialog>
  <UnsavedChangesDialog :open="confirmOpen" @cancel="transition.cancel" @confirm="transition.confirm" />
</template>
