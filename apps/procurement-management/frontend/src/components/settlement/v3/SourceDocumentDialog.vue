<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import BusinessDialog from '../../procurement/BusinessDialog.vue';
import PurchaseContractSummary from '../../procurement/PurchaseContractSummary.vue';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import { label, money } from '../../../domain/settlement-v3.js';
import { PURCHASE_LABELS } from '../../../domain/constants.js';
import { apiFetchRaw } from '../../../api.js';
import { API } from '../../../data/server/common.js';
import '../../../styles/purchase-detail.css';

const props = defineProps({ ws: Object, record: Object, suspended: Boolean });
const emit = defineEmits(['close', 'action']);
const row = ref(null), document = ref(null), loading = ref(false), error = ref('');
const title = computed(() => row.value?.kind === 'outsource' ? '委外单详情' : row.value ? '采购单详情' : '单据详情');
let sequence = 0, disposed = false;
const opener = window.document.activeElement;

async function reload() {
  const serial = ++sequence, identity = props.ws.identity, { id, kind } = props.record;
  const current = () => !disposed && serial === sequence && identity === props.ws.identity && id === props.record.id && kind === props.record.kind;
  loading.value = true;
  error.value = '';
  try {
      // Both reads retain settlement permissions, including finance-only users.
      // Never load the procurement workbench or a full warehouse snapshot here.
      const [source, detail] = await Promise.all([
        props.ws.gateway.source('goods', id), props.ws.gateway.get(`purchases/${id}`),
      ]);
      if (!current()) return;
      const value = source.item.source;
      if (!['purchase', 'outsource'].includes(value.kind) || detail.item.summary.id !== id || !Array.isArray(detail.item.lines)) throw new Error('单据资料不完整，请重新读取核对');
      row.value = value;
      document.value = {
        id, number: value.number, purchaseOrderNumber: value.number,
        contractKind: value.kind === 'outsource' ? 'outsourcing' : 'purchase',
        supplier: value.supplierName, buyer: detail.item.summary.buyerName || props.ws.metadata.people.find(person => person.userId === value.buyerUserId)?.name,
        due: value.requiredDate, note: value.note,
        server: { lines: detail.item.lines, requiredDate: value.requiredDate },
        sourceOrderNo: detail.item.summary.sourceOrderNo,
      };
  } catch (cause) {
    if (current()) error.value = cause.message || '单据读取失败，请重试';
  } finally {
    if (current()) loading.value = false;
  }
}
function action(type, extra = {}) {
  if (loading.value || error.value || !row.value) return;
  emit('action', { type, kind: 'sources', row: row.value, ...extra });
}
async function original(file, download = false) {
  const popup = download ? null : window.open('about:blank', '_blank');
  if (!download && !popup) { error.value = '请允许打开附件窗口'; return; }
  try {
    const response = await apiFetchRaw(`${API}/attachments/${file.id}/download`);
    if (!response.ok) throw new Error('附件读取失败，请核对权限后重试');
    const url = URL.createObjectURL(await response.blob());
    if (download) { const anchor = window.document.createElement('a'); anchor.href = url; anchor.download = file.filename; anchor.click(); }
    else popup.location.href = url;
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  } catch (cause) { popup?.close(); if (!disposed) error.value = cause.message; }
}
watch(() => [props.ws.identity, props.record.id, props.record.kind], () => { row.value = null; document.value = null; void reload(); }, { immediate: true });
watch(() => props.ws.current.loading, (value, previous) => { if (previous && !value) void reload(); });
onBeforeUnmount(() => {
  disposed = true; sequence++;
  nextTick(() => { if (opener?.isConnected && window.document.activeElement === window.document.body) opener.focus({ preventScroll: true }); });
});
</script>

<template>
  <BusinessDialog open :title="title" :subtitle="row?.number" panel-class="pm-purchase-detail-dialog" :suspended="suspended" @close="emit('close')">
    <div class="pm-purchase-body pm-dialog-body pm-purchase-detail-body" :aria-busy="loading">
      <p v-if="loading" role="status">{{row ? '正在刷新单据，保留上次结果…' : '正在读取正式单据…'}}</p>
      <template v-if="row">
        <section class="pm-info-section"><h3>单据资料</h3><dl class="pm-fields-grid">
          <div><dt>公司账套</dt><dd>{{row.ledgerName || '未注明'}}</dd></div>
          <div><dt>当前状态</dt><dd>{{PURCHASE_LABELS[row.status] || label(row.status)}}</dd></div>
          <div v-if="document?.sourceOrderNo"><dt>来源订单</dt><dd>{{document.sourceOrderNo}}</dd></div>

        </dl></section>
        <PurchaseContractSummary v-if="document" :purchase="document" view="order" />
        <section v-if="row.note" class="pm-info-section"><h3>备注</h3><p class="pm-preserve-lines">{{row.note}}</p></section>
        <section class="pm-info-section"><h3>结算情况</h3><dl class="pm-fields-grid">
          <div><dt>当前可申请</dt><dd>{{row.available == null ? '未提供' : money(row.available)}}</dd></div>
          <div><dt>实际已付</dt><dd>{{row.paid == null ? '未提供' : money(row.paid)}}</dd></div>
          <div><dt>申请占用</dt><dd>{{row.reserved == null ? '未提供' : money(row.reserved)}}</dd></div>
          <div><dt>结算约定</dt><dd class="pm-preserve-lines">{{row.settlementText || '未填写'}}</dd></div>
        </dl></section>
        <section v-if="row.files?.length" class="pm-info-section"><h3>原件及附件</h3><p v-for="file in row.files" :key="file.id"><button class="pm-link-button" type="button" @click="original(file)">{{file.filename}}</button> <button class="pm-link-button" type="button" @click="original(file,true)">下载</button></p></section>
      </template>
    </div>
    <p v-if="error" class="pm-form-error" role="alert">{{error}} <ProcurementDisabledHint :disabled="loading" reason="正在读取单据，请稍候。"><button type="button" class="pm-link-button" :disabled="loading" @click="reload">重新读取</button></ProcurementDisabledHint></p>
    <footer class="pm-dialog-footer pm-purchase-detail-footer">
      <button type="button" class="pm-button secondary" @click="emit('close')">关闭</button>
      <template v-if="row && !loading && !error">
        <button v-if="ws.purchaser" type="button" class="pm-button secondary" @click="action('policy')">结算约定</button>
        <button v-if="ws.purchaser" type="button" class="pm-button secondary" @click="action('advance')">登记员工垫付</button>
        <template v-if="ws.finance"><button type="button" class="pm-button secondary" @click="action('adjustment')">应付调整</button><button type="button" class="pm-button secondary" @click="action('refund')">登记退款</button></template>
        <button v-if="ws.purchaser" type="button" class="pm-button pm-primary" @click="action('ticket',{seed:{sources:[row],kind:'goods'}})">申请付款</button>
      </template>
    </footer>
  </BusinessDialog>
</template>
