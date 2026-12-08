<script setup>
import { quantity } from '../../data/workshop-presentation.js';
defineProps({ group: Object, expanded: Boolean, selectedCount: Number });
defineEmits(['toggle']);
</script>
<template>
  <button type="button" class="ws-document-group-toggle" :aria-expanded="expanded" :aria-label="`${expanded ? '折叠' : '展开'}产品分组 ${group.name}`" @click="$emit('toggle')">
    <span aria-hidden="true">{{ expanded ? '▾' : '▸' }}</span><strong>{{ group.name }}</strong>
    <span v-if="group.product">{{ group.product.code }} · 订单需求 {{ quantity(group.product.quantity) }} {{ group.product.unit }}</span>
    <span>{{ group.lines.length }} 项<span v-if="selectedCount != null"> · 已选 {{ selectedCount }} 项</span></span>
  </button>
</template>
