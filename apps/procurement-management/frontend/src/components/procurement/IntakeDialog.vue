<script setup>
import OperationLedgerField from './OperationLedgerField.vue';
import { createValidationGate } from '../../validation/validation-gate.js';
import { procurementRules } from '../../validation/procurement-rules.js';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import { computed, nextTick, ref } from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import BusinessDialog from './BusinessDialog.vue';
import IntakeEditor from './IntakeEditor.vue';
import TaskSourceSheet from './TaskSourceSheet.vue';
import { canReview, canReceiveTask, canRequestSourceChange } from '../../domain/access.js';
import { taskResponsibilityReason, receiptOwnProductsReason } from '../../domain/task-responsibility.js';
import { intakeIssues, intakeStatusLabel, receiptSelection } from '../../domain/intake.js';

import '../../styles/intake-dialog.css';
import '../../styles/intake-compact.css';
import '../../styles/intake-review.css';
import '../../styles/intake-receive.css';
const props = defineProps({ form: Object, task: Object, state: Object, draft: Object, errors: Object, error: String, busy: Boolean, suspended: Boolean, validationGate: Object });
const validation = props.validationGate || createValidationGate();
const emit = defineEmits(['close', 'submit']);
const sourceOpen = ref(false), body = ref(null);
let sourceTrigger, scrollPosition = 0;
const reviewing = computed(() => props.form.kind === 'review');
const receipt = computed(() => receiptSelection(props.task, props.draft));
const confirmReceiptLabel = computed(() => {
  if (!receipt.value.reassignments.length) return '确认接收';
  return receipt.value.productIds.length ? '确认接收并改派' : '确认改派';
});

const compactReview = computed(() => (reviewing.value));
const compactReceipt = computed(() => (props.form.kind === 'receive'));
const compactLayout = computed(() => compactReview.value || compactReceipt.value);
const panelClass = computed(() => ['pm-intake-dialog', compactLayout.value && 'pm-intake-compact-dialog', compactReview.value && 'pm-intake-review-dialog', compactReceipt.value && 'pm-intake-receive-dialog'].filter(Boolean).join(' '));
const headerHelp = computed(() => reviewing.value
  ? readonly.value ? '查看订单信息和采购分工' : '核对订单信息、交期和采购分工'
  : readonly.value ? '查看产品接收记录' : '核对产品及交期，确认接收或改派');
const compatibilityReason = computed(() => props.form.kind === 'requestSourceChange' ? '' : taskResponsibilityReason(props.state) || (props.form.kind === 'receive' ? receiptOwnProductsReason(props.state) : ''));
const readonly = computed(() => Boolean(compatibilityReason.value) || (props.form.kind === 'requestSourceChange' ? !canRequestSourceChange(props.state,props.task) : reviewing.value ? props.task.server.status !== 'pending_review' || !canReview(props.state) : !['pending_receive','partially_received'].includes(props.task.server.status) || !canReceiveTask(props.state, props.task)));
const issues = computed(() => readonly.value ? [] : reviewing.value ? intakeIssues(props.task, props.state, props.draft, { includeMissing: false }) : props.form.kind === 'receive' && !props.draft.productIds?.length ? ['请勾选本次需要办理的产品'] : []);
function openSource() {
  sourceTrigger = document.activeElement;
  scrollPosition = body.value?.scrollTop || 0;
  sourceOpen.value = true;
}
async function closeSource() {
  sourceOpen.value = false;
  await nextTick();
  // Restore after both modal focus managers have resumed the approval layer.
  setTimeout(() => { if (body.value) body.value.scrollTop = scrollPosition; sourceTrigger?.focus({ preventScroll: true }); }, 0);
}
function submit(decision = 'approve') {
  if (!validation.validate({ action: decision })) return;
  if (props.busy || readonly.value || sourceOpen.value || props.suspended || (decision === 'approve' && issues.value.length)) return;
  emit('submit', decision);
}
</script>
<template>
  <BusinessDialog open :title="reviewing ? '接单审批' : '接收采购任务'" :subtitle="`${task.source?.number || task.number} · ${task.customer || '未注明客户'}`" :panel-class="panelClass" :suspended="suspended || sourceOpen" :busy="busy" @close="emit('close')">
    <template v-if="compactLayout" #title-extra><strong class="pm-intake-status-badge">{{ intakeStatusLabel(task) }}</strong><span class="pm-intake-header-help">{{ headerHelp }}</span></template>
    <ProcurementDisabledHint v-form-validation="{ gate: validation, errors, rules: action => procurementRules(form.kind, draft, action), only: (key, action) => action !== 'return' || key === 'note' }" as="form" region :disabled="busy" reason="正在提交接单处理结果，请稍候。" label="接单处理表单" class="pm-dialog-form" novalidate @submit.prevent="submit()">
      <div ref="body" class="pm-dialog-body pm-intake-body"><OperationLedgerField  :model-value="task.server?.ledgerId||task.accountId" :state="state" readonly/><p v-if="compatibilityReason" class="pm-inline-info" role="status">{{ compatibilityReason }}</p><IntakeEditor :state="state" :form="form" :task="task" :draft="draft" :errors="errors" :readonly="readonly" :compact-layout="compactLayout" @source="openSource" /><div v-if="issues.length" class="pm-intake-blockers" role="status"><strong>{{ reviewing ? '请补齐资料后再审批通过' : '请核对本次接收产品' }}</strong><ul><li v-for="issue in issues" :key="issue">{{ issue }}</li></ul><p v-if="reviewing">仍可填写原因，退回修改。</p></div></div>
      <div v-if="compactReview && issues.length" class="pm-intake-problem-summary" role="status">有 {{ issues.length }} 项待处理问题，补齐后可审批；仍可退回修改</div>
      <div v-if="error" class="pm-form-error" role="alert">{{ error }}</div>
      <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button type="button" class="pm-button" :disabled="busy" @click="emit('close')">关闭</button></ProcurementDisabledHint><template v-if="!readonly"><ProcurementDisabledHint v-if="reviewing" :disabled="busy" reason="正在办理操作，请稍候再试。"><button data-validation-submit="return" type="button" class="pm-button pm-danger" :disabled="busy" @click="submit('return')">退回修改</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy || (reviewing && Boolean(issues.length))" :reason="(busy) ? ('正在办理操作，请稍候再试。') : (Boolean(issues.length)) ? (`请先处理审批问题：${issues.join('；')}`) : ''"><button data-validation-submit="approve" type="submit" class="pm-button pm-primary" :disabled="busy || (reviewing && Boolean(issues.length))">{{ busy ? '正在提交…' : reviewing ? '审批通过' : confirmReceiptLabel }}</button></ProcurementDisabledHint></template></footer>
    </ProcurementDisabledHint>
  </BusinessDialog>
  <PlatformDetailDrawer :open="sourceOpen" labelled-by="pm-intake-source-title" :suspended="suspended" @close="closeSource"><header class="pm-drawer-header"><div><h2 id="pm-intake-source-title">{{ task.sourceType || '来源单' }}</h2><p>{{ task.source?.number || task.number }}</p></div><button type="button" class="pm-icon-button" aria-label="关闭来源单预览" @click="closeSource">×</button></header><div class="pm-drawer-body"><TaskSourceSheet :task="task" /></div><footer class="pm-drawer-footer"><button type="button" class="pm-button" @click="closeSource">返回{{ reviewing ? '审批' : '接收' }}</button></footer></PlatformDetailDrawer>
</template>
