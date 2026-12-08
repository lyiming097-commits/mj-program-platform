<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

const props = defineProps({ row: Object, finance: Boolean, canApprove: Boolean, manager: Boolean, writable: Boolean, userId: String });
const emit = defineEmits(['edit']);
const own = () => props.manager || props.row.requesterUserId === props.userId;
const reason = '当前账套只读、数据正在加载或单据已锁定，请核对状态后操作。';
</script>

<template>
  <ProcurementDisabledHint v-if="row.status === 'pool' && own()" :disabled="!writable" :reason="reason">
    <button class="pm-link-button" :disabled="!writable" @click="emit('edit', 'withdraw', {}, row)">撤回申请</button>
  </ProcurementDisabledHint>
  <ProcurementDisabledHint v-if="canApprove && row.status === 'pool'" :disabled="!writable" :reason="reason">
    <button class="pm-link-button" :disabled="!writable" @click="emit('edit', 'accept', {}, row)">核对 / 受理</button>
  </ProcurementDisabledHint>
  <ProcurementDisabledHint v-if="canApprove && ['pool', 'running', 'partial'].includes(row.status) && Number(row.paid) <= 0" :disabled="!writable" :reason="reason">
    <button class="pm-link-button danger" :disabled="!writable" @click="emit('edit', 'return', {}, row)">退回</button>
  </ProcurementDisabledHint>
  <ProcurementDisabledHint v-if="finance && ['running', 'partial'].includes(row.status)" :disabled="!writable" :reason="reason">
    <button class="pm-link-button" :disabled="!writable" @click="emit('edit', 'pay', {}, row)">登记付款</button>
  </ProcurementDisabledHint>
  <ProcurementDisabledHint v-if="['returned', 'withdrawn'].includes(row.status) && own()" :disabled="!writable" :reason="reason">
    <button class="pm-link-button" :disabled="!writable" @click="emit('edit', 'resubmit', {}, row)">修改重提</button>
  </ProcurementDisabledHint>
</template>
