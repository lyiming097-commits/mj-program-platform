<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue';
import { apiPost } from '@/api';

const props = defineProps({
  contractId: { type: String, required: true },
  revision: { type: String, required: true },
  sourceRevision: { type: String, default: '' },
  workflow: { type: Object, default: null },
  approvalActions: { type: Array, default: null },
  signBlocked: { type: String, default: '' },
  sourceChanged: Boolean,
  dirty: Boolean,
  disabled: Boolean,
});
const emit = defineEmits(['changed', 'busy-change', 'dirty-change']);
const actions = {
  submit: { label: '提交审核', prompt: '提交后锁定草稿，审核通过或被驳回后可在此查看结果。' },
  sign: { label: '合同签订完成', prompt: '请确认双方已经签订合同。登记后合同将锁定。' },
  voidRequest: { label: '合同作废', prompt: '提交作废申请，待审核通过后标记已作废。', reason: true },
  preorder: { label: '预订单申请', prompt: '请填写理由并提交预订单申请。', reason: true },
  approve: { label: '审核通过', prompt: '确认通过本次合同审核？' },
  reject: { label: '驳回合同', prompt: '驳回后可以修改合同草稿并重新提交。', reason: true },
  voidApprove: { label: '批准作废', prompt: '确认批准本次合同作废申请？' },
  voidReject: { label: '驳回作废', prompt: '驳回后恢复已签订状态。', reason: true },
  preorderApprove: { label: '批准预订单', prompt: '确认批准本次预订单申请？' },
  preorderReject: { label: '驳回预订单', prompt: '请填写预订单申请的驳回原因。', reason: true },
};
const available = computed(() => Object.keys(actions).filter(key => props.workflow?.allowed?.includes(key)
  && (!props.approvalActions || props.approvalActions.includes(key))));
const primaryActions = ['submit', 'sign', 'voidRequest', 'preorder'];
const reviewActions = computed(() => available.value.filter(action => !primaryActions.includes(action)));
const status = computed(() => props.workflow?.status);
const primaryChecks = computed(() => ({
  submit: ['pending', 'approved', 'signed', 'voidPending', 'void'].includes(status.value),
  sign: ['signed', 'voidPending', 'void'].includes(status.value),
  preorder: ['pending', 'approved'].includes(props.workflow?.preorderStatus),
}));
const voidLabel = computed(() => ({ void: '合同已作废', voidPending: '合同作废待审核' }[status.value] || actions.voidRequest.label));
const active = ref('');
const reason = ref('');
const pending = ref(false);
const error = ref('');
const dialog = ref(null);
const title = useId();
const current = computed(() => actions[active.value]);
let initiator;

function disabledReason(action) {
  if (pending.value || props.disabled) return '正在处理合同';
  if (props.dirty || !props.contractId) return '请先保存合同草稿';
  if (action === 'sign' && props.signBlocked) return props.signBlocked;
  if (props.sourceChanged && ['submit', 'approve', 'sign', 'preorder', 'preorderApprove'].includes(action)) {
    return status.value === 'draft' ? '请核对最新商机资料并保存合同草稿' : '已提交的资料已变化，请退回草稿后核对';
  }
  if (available.value.includes(action)) return '';
  return { submit: '仅可提交待编辑的合同草稿', sign: '审核通过后由有权限的人员确认签订',
    voidRequest: '合同签订完成后方可申请作废' }[action] || '当前状态或账号无此操作权限';
}

async function open(action, event) {
  if (disabledReason(action)) return;
  initiator = event.currentTarget;
  active.value = action;
  reason.value = '';
  error.value = '';
  await nextTick();
  dialog.value?.showModal();
}
function close() {
  if (pending.value) return;
  dialog.value?.close();
  active.value = '';
  reason.value = '';
  initiator?.focus({ preventScroll: true });
}
async function confirmAction() {
  const action = active.value;
  if (!current.value || disabledReason(action) || (current.value.reason && !reason.value.trim())) return;
  pending.value = true;
  error.value = '';
  try {
    const result = await apiPost(`/api/crm/workbench-contracts/${encodeURIComponent(props.contractId)}/actions`, {
      action,
      revision: props.revision,
      sourceRevision: props.sourceRevision,
      workflowRevision: props.workflow.revision,
      reason: reason.value.trim(),
    });
    pending.value = false;
    close();
    emit('changed', result, action);
  } catch (cause) {
    error.value = cause?.message || '合同操作失败';
  } finally {
    pending.value = false;
  }
}

watch(pending, value => emit('busy-change', value), { flush: 'sync' });
watch(() => Boolean(active.value && reason.value.trim()), value => emit('dirty-change', value), { flush: 'sync' });
onBeforeUnmount(() => { emit('busy-change', false); emit('dirty-change', false); });
</script>

<template>
  <slot name="start" />
  <span v-if="!approvalActions" class="contract-action-status" :title="disabledReason('submit') || actions.submit.label">
    <input type="checkbox" :checked="primaryChecks.submit" disabled aria-label="提交审核状态" />
    <button type="button" class="contract-action-button" :disabled="!!disabledReason('submit')" @click="open('submit', $event)">{{ actions.submit.label }}</button>
  </span>
  <slot name="output" />
  <template v-if="!approvalActions">
    <span class="contract-action-status" :title="disabledReason('sign') || actions.sign.label">
      <input type="checkbox" :checked="primaryChecks.sign" disabled aria-label="合同签订完成状态" />
      <button type="button" class="contract-action-button contract-action-positive" :disabled="!!disabledReason('sign')" @click="open('sign', $event)">{{ actions.sign.label }}</button>
    </span>
    <button type="button" class="contract-action-button contract-action-danger" :disabled="!!disabledReason('voidRequest')"
      :title="disabledReason('voidRequest') || voidLabel" @click="open('voidRequest', $event)">{{ voidLabel }}</button>
    <span class="contract-action-status" :title="disabledReason('preorder') || actions.preorder.label">
      <input type="checkbox" :checked="primaryChecks.preorder" disabled aria-label="预订单申请状态" />
      <button type="button" class="contract-action-button contract-action-danger" :disabled="!!disabledReason('preorder')" @click="open('preorder', $event)">{{ actions.preorder.label }}</button>
    </span>
  </template>
  <button v-for="action in reviewActions" :key="action" type="button" class="contract-action-button"
    :class="{ 'contract-action-danger': ['reject', 'voidReject', 'preorderReject'].includes(action) }"
    :disabled="!!disabledReason(action)" :title="disabledReason(action) || actions[action].label"
    @click="open(action, $event)">{{ actions[action].label }}</button>
  <slot name="end" />
  <dialog v-if="current" ref="dialog" class="contract-action-dialog" data-crm-overlay-root :aria-labelledby="title"
    @cancel.prevent="close">
    <form @submit.prevent="confirmAction">
      <header><h3 :id="title">{{ current.label }}</h3><button type="button" class="contract-action-button" :disabled="pending" autofocus @click="close">关闭</button></header>
      <div class="contract-action-body">
        <p>{{ current.prompt }}</p>
        <label>
          {{ current.reason ? '原因（必填）' : '备注' }}
          <textarea v-model="reason" rows="3" maxlength="1000" :required="current.reason" :disabled="pending" />
        </label>
        <p v-if="error" class="contract-action-error" role="alert">{{ error }}</p>
      </div>
      <footer><button type="submit" class="contract-action-button contract-action-positive"
        :disabled="pending || (current.reason && !reason.trim())">{{ pending ? '处理中…' : '确认' + current.label }}</button></footer>
    </form>
  </dialog>
</template>

<style scoped>
.contract-action-button { min-height:28px; padding:4px 7px; border:1px solid #dbe4ef; border-radius:4px; background:#fff; color:#174aa7; font-size:12px; white-space:nowrap; }
.contract-action-positive { border-color:#2056b8; background:#2056b8; color:#fff; }
.contract-action-danger { border-color:#ebc7bf; color:#a83324; }
.contract-action-button:disabled { opacity:.5; cursor:not-allowed; }
.contract-action-status { display:inline-flex; align-items:center; gap:3px; white-space:nowrap; }
.contract-action-status input { margin:0; accent-color:#2056b8; }
.contract-action-dialog { position:fixed; inset:0; margin:auto; padding:0; width:min(690px, calc(100vw - 22px)); max-height:88vh; border:1px solid #dbe4ef; border-radius:8px; color:#1f2937; background:#fff; font-size:13px; }
.contract-action-dialog::backdrop { background:#192c4673; }
.contract-action-dialog header,.contract-action-dialog footer { display:flex; align-items:center; justify-content:space-between; padding:7px 11px; border-bottom:1px solid #dbe4ef; background:#f4f7fc; }
.contract-action-dialog footer { justify-content:flex-end; border-top:1px solid #dbe4ef; border-bottom:0; }
.contract-action-dialog h3 { font-size:15px; font-weight:600; }
.contract-action-body { display:grid; gap:9px; padding:9px 11px; }
.contract-action-body label { display:grid; gap:4px; }
.contract-action-body textarea { width:100%; padding:6px; border:1px solid #cbd5e1; border-radius:4px; }
.contract-action-error { color:#b91c1c; }
</style>
