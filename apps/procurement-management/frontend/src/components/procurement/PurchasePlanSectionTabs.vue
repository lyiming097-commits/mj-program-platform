<script setup>
defineProps({ documentMaking: Boolean, outsourcing: Boolean });
const emit = defineEmits(['change']);
</script>

<template>
  <nav class="pm-node-tabs" :aria-label="outsourcing?'委外跟进工作区':'到货跟进工作区'">
    <button type="button" :aria-pressed="!documentMaking" :class="{ active: !documentMaking }" @click="emit('change', null)">{{outsourcing?'跟进列表':'到货跟进'}}</button>
    <button type="button" :aria-pressed="documentMaking" :class="{ active: documentMaking }" @click="emit('change', 'documents')">单据制作</button>
  </nav>
</template>
