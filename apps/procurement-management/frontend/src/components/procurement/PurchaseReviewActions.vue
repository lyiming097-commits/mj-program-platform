<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import ProcurementLoadingState from '../common/ProcurementLoadingState.vue';

defineProps({ busy: Boolean, decision: String, canApprove: Boolean });
const emit = defineEmits(['close', 'submit']);
</script>

<template>
  <ProcurementDisabledHint as="footer" region :disabled="busy" reason="正在提交采购审批结果，请稍候。" label="采购审批操作" class="pm-dialog-footer">
    <button type="button" class="pm-button" :disabled="busy" @click="emit('close')">取消</button>
    <button v-if="canApprove" type="button" class="pm-button pm-danger" :disabled="busy" @click="emit('submit', 'return')">
      <ProcurementLoadingState v-if="busy && decision === 'return'" variant="button" label="正在退回…" request-key="purchase-review:return" submission />
      <template v-else>退回修改</template>
    </button>
    <button v-if="canApprove" type="button" class="pm-button pm-primary" :disabled="busy" @click="emit('submit', 'approve')">
      <ProcurementLoadingState v-if="busy && decision === 'approve'" variant="button" label="正在审批…" request-key="purchase-review:approve" submission />
      <template v-else>审批通过</template>
    </button>
  </ProcurementDisabledHint>
</template>
