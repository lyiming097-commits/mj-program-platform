<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { STAGES } from '../../domain/constants.js';
import StatusBadge from './StatusBadge.vue';
defineProps({ tickets: Array, emptyText: String, writable: Boolean, showComplete: { type: Boolean, default: true } });
const emit = defineEmits(['action']);
</script>
<template>
  <ul class="pm-document-list" aria-label="催办记录">
    <li v-for="ticket in tickets" :key="ticket.id">
      <strong>{{ ticket.orderId }} · {{ ticket.orderName || '未命名订单' }}</strong>
      <small>{{ STAGES.find(([id]) => id === ticket.stepId)?.[1] || ticket.stepId }} · {{ ticket.from }} 催办 {{ ticket.to }} · {{ ticket.createdAt }}</small>
      <StatusBadge :value="ticket.status === 'done' ? '已办结' : '催办中'"/>
      <p>{{ ticket.content }}</p>
      <span v-for="(file, index) in ticket.files || []" :key="index">{{ typeof file === 'string' ? file : file.name }}</span>
      <small v-if="ticket.completedNote">办结说明：{{ ticket.completedNote }}</small>
      <small>要求办结：{{ ticket.dueDate || '未填写' }}<template v-if="ticket.completedAt"> · 实际办结：{{ ticket.completedAt }}</template></small>
      <ProcurementDisabledHint v-if="showComplete && ticket.status === 'open'" :disabled="!writable" :reason="readOnlyReason()"><button type="button" class="pm-button pm-small" :disabled="!writable" @click="emit('action', 'completeUrge', {taskId: ticket.orderId, ticketId: ticket.id})">办结</button></ProcurementDisabledHint>
    </li>
  </ul>
  <p v-if="!tickets.length" class="pm-muted">{{ emptyText }}</p>
</template>
