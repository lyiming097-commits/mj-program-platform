<script setup>
import { computed } from 'vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';
import { isContractCurrent } from '../../domain/contracts.js';
import { canReview, canOrderPurchase } from '../../domain/access.js';

const props = defineProps({ purchase: Object, state: Object, writable: Boolean, editable: Boolean, busy: Boolean, embedded: Boolean, blockedReason: String, prepareBeforeSubmit: Boolean });
const emit = defineEmits(['close', 'action', 'command']);
const outsourcing = computed(() => props.purchase.contractKind === 'outsourcing');
const editReason = computed(() => !props.writable ? readOnlyReason(props.state) : !props.editable ? '当前账号无此合同的编辑权限，需要采购应用权限。' : '');
const blocked = computed(() => props.busy ? '正在处理合同，请稍候再操作。' : props.blockedReason || '');
const submitReason = computed(() => blocked.value || editReason.value
  || (!props.prepareBeforeSubmit && !isContractCurrent(props.purchase) ? '合同尚未生成或内容已变化，请先重新生成合同。' : ''));
const reviewReason = computed(() => blocked.value || (!props.writable ? readOnlyReason(props.state) : '')
  || (props.state.server && !canReview(props.state) ? '需要应用管理员或采购主管审批权限。' : ''));
const orderReason = computed(() => blocked.value || (!props.writable ? readOnlyReason(props.state) : '')
  || (!canOrderPurchase(props.state, props.purchase) ? '下单需要采购应用权限。' : ''));
function action(kind) { emit('action', kind, { purchaseId: props.purchase.id }); }
</script>

<template>
  <ProcurementDisabledHint :as="embedded ? 'div' : 'footer'" region :disabled="busy" reason="正在处理合同，请稍候再操作。" label="合同操作" :class="embedded ? 'pm-contract-workflow-actions' : 'pm-drawer-footer'">
    <ProcurementDisabledHint v-if="!embedded" :disabled="busy" reason="正在处理合同，请稍候再关闭。"><button type="button" class="pm-button" :disabled="busy" @click="emit('close')">关闭</button></ProcurementDisabledHint>
    <slot name="related" />
    <template v-if="['draft', 'returned'].includes(purchase.status)">
      <ProcurementDisabledHint v-if="!embedded" :disabled="Boolean(editReason) || busy" :reason="blocked || editReason"><button type="button" class="pm-button" :disabled="Boolean(editReason) || busy" @click="action('purchase')">{{purchase.contractNumber||purchase.generated?'编辑合同':'制作合同'}}</button></ProcurementDisabledHint>
      <ProcurementDisabledHint :disabled="Boolean(submitReason)" :reason="submitReason"><button type="button" class="pm-button pm-primary" :disabled="Boolean(submitReason)" @click="emit('command', 'submitPurchase', { purchaseId: purchase.id })">提交采购审批</button></ProcurementDisabledHint>
    </template>
    <ProcurementDisabledHint v-if="purchase.status === 'pending'" :disabled="Boolean(reviewReason)" :reason="reviewReason"><button type="button" class="pm-button pm-primary" :disabled="Boolean(reviewReason)" @click="action('purchaseReview')">处理采购审批</button></ProcurementDisabledHint>
    <ProcurementDisabledHint v-if="purchase.status === 'approved'" :disabled="Boolean(orderReason)" :reason="orderReason"><button type="button" class="pm-button pm-primary" :disabled="Boolean(orderReason)" @click="emit('command', 'orderPurchase', { purchaseId: purchase.id })">{{ outsourcing ? '确认委外下单' : '确认下单' }}</button></ProcurementDisabledHint>
  </ProcurementDisabledHint>
</template>
