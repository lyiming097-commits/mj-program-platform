<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import { canReviseQuantity } from '../../domain/commands/quantity-revision.js';
defineProps({part:Object,purchase:Object,state:Object,suggested:Number});
const emit=defineEmits(['action']);
</script>
<template><div v-if="purchase&&Number(purchase.quantity)!==suggested" class="pm-inline-warning"><span>当前合同数量 {{ formatDecimal(purchase.quantity) }} {{part.unit}}，建议数量 {{suggested}} {{part.unit}}。</span><button v-if="canReviseQuantity(state,purchase)" type="button" class="pm-button pm-small" @click="emit('action','quantityRevision',{purchaseId:purchase.id,quantity:suggested})">按建议数量修改合同</button></div></template>
