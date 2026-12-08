<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import ProcurementLoadingState from '../common/ProcurementLoadingState.vue';
import PurchaseDetailActions from './PurchaseDetailActions.vue';
import { isContractCurrent } from '../../domain/contracts.js';

defineProps({ draft: Object, busy: Boolean, busyAction: String, previewOpen: Boolean, purchase: Object, state: Object, writable: Boolean, readonly: Boolean, saving: Boolean, saveStatus: String, saveFailure: Object });
const emit = defineEmits(['action', 'close', 'workflow-action', 'command', 'retry']);
</script>

<template>
  <footer class="pm-dialog-footer pm-contract-editor-footer">
    <div class="pm-contract-document-actions">
      <span v-if="!readonly" class="pm-contract-save-status" :class="{ 'pm-contract-save-failed': saveFailure }" role="status" aria-live="polite">{{ saveStatus }}</span>
      <ProcurementDisabledHint v-if="!readonly && saveFailure && saveFailure.status !== 409" :disabled="busy || saving" reason="正在保存合同，请稍候再重试。"><button type="button" class="pm-button pm-small" :disabled="busy || saving" @click="emit('retry')">重试自动保存</button></ProcurementDisabledHint>
      <span v-if="draft.generated" class="pm-contract-version">V{{ draft.generated.version }} · {{ isContractCurrent(draft) ? '已生成' : '内容已修改' }}</span>
    </div>
    <div class="pm-contract-save-actions">
      <ProcurementDisabledHint :disabled="busy || saving" reason="正在处理合同，请稍候再关闭。"><button type="button" class="pm-button" :disabled="busy || saving" @click="emit('close')">关闭</button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="busy" reason="正在处理合同，请稍候再试。"><button type="button" class="pm-button" :disabled="busy" :aria-expanded="previewOpen" @click="emit('action', 'preview')">
        <ProcurementLoadingState v-if="busyAction === 'preview'" variant="button" label="正在预览…" :request-key="`${draft.id || ''}:preview`" /><template v-else>{{ previewOpen ? '收起预览' : '预览合同' }}</template>
      </button></ProcurementDisabledHint>
      <ProcurementDisabledHint v-if="draft.contractKind==='outsourcing'" :disabled="busy || readonly && !isContractCurrent(draft)" :reason="busy?'正在处理合同，请稍候再试。':'当前合同版本不可用，请联系采购负责人核对。'"><button type="button" class="pm-button" :disabled="busy || readonly && !isContractCurrent(draft)" @click="emit('action','print')"><ProcurementLoadingState v-if="busyAction==='print'" variant="button" label="正在打印…" :request-key="`${draft.id||''}:print`"/><template v-else>打印委外合同</template></button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="busy || readonly && !isContractCurrent(draft)" :reason="busy ? '正在处理合同，请稍候再试。' : '当前合同版本不可用，请联系采购负责人核对。'"><button type="button" class="pm-button" :disabled="busy || readonly && !isContractCurrent(draft)" @click="emit('action', 'export')">
        <ProcurementLoadingState v-if="busyAction === 'export'" variant="button" label="正在导出…" :request-key="`${draft.id || ''}:export`" /><template v-else>{{ draft.server?.contractSource==='supplier_upload'?'下载合同原件':draft.contractKind === 'outsourcing' ? '下载委外合同 PDF' : '导出 PDF' }}</template>
      </button></ProcurementDisabledHint>
      <PurchaseDetailActions v-if="purchase" embedded prepare-before-submit :purchase="purchase" :state="state" :writable="writable" :editable="!readonly" :busy="busy" :blocked-reason="saveFailure?.status === 409 ? '合同已被其他人修改，请重新加载并核对。' : ''" @action="(kind, payload) => emit('workflow-action', kind, payload)" @command="(kind, payload) => emit('command', kind, payload)">
        <template #related>
          <ProcurementDisabledHint :disabled="busy || saving" reason="正在保存或处理合同，请稍候再切换。"><button type="button" class="pm-button" :disabled="busy || saving" @click="emit('workflow-action', 'purchase-order-detail', { purchaseId: purchase.id })">{{purchase.contractKind==='outsourcing'?'委外单办理':'采购单办理'}}</button></ProcurementDisabledHint>
        </template>
      </PurchaseDetailActions>
      <ProcurementDisabledHint v-else-if="!readonly" :disabled="busy || !writable" :reason="busy ? '正在处理合同，请稍候再操作。' : '请先选择有效账套并等待数据加载完成。'"><button type="button" class="pm-button pm-primary" :disabled="busy || !writable" @click="emit('command', 'submitPurchase', {})">提交采购审批</button></ProcurementDisabledHint>
    </div>
  </footer>
</template>
