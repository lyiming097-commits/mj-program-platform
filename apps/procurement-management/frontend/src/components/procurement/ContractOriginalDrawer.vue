<script setup>
import { useId } from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { X } from '@lucide/vue';
import '../../styles/contract-original.css';
defineProps({original:Object,suspended:Boolean});
defineEmits(['close']);
const titleId=`contract-original-${useId()}`;
</script>
<template>
  <PlatformDetailDrawer :open="Boolean(original)" :suspended="suspended" :labelled-by="titleId" @close="$emit('close')">
    <header class="pm-drawer-header"><div><h2 :id="titleId">合同原件</h2><p>{{original?.filename}}</p></div><button class="pm-icon-button" aria-label="关闭合同原件" @click="$emit('close')"><X :size="19"/></button></header>
    <div class="pm-drawer-body"><iframe v-if="original?.contentType==='application/pdf'" class="pm-contract-original-frame" :src="original.url" title="合同原件 PDF"/><img v-else-if="original" class="pm-contract-original-image" :src="original.url" alt="供应商合同原件"/></div>
  </PlatformDetailDrawer>
</template>
