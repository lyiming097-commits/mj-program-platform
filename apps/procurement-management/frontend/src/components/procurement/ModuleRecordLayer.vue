<script setup>
import { nextTick, ref, watch } from 'vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { FileText, X } from '@lucide/vue';
import ProcurementLoadingState from '../common/ProcurementLoadingState.vue';
const props=defineProps({node:Object,suspended:Boolean,workshop:Boolean,busy:Boolean});
const emit=defineEmits(['close','mounted']);
const body=ref(null),title=ref('记录详情');
watch(()=>props.node,async node=>{
  if(!node)return;
  title.value=node.querySelector('h2,h3,.modal-title,.workshop-sub-modal-head strong')?.textContent||node.getAttribute('aria-label')||'记录详情';
  await nextTick();
  if(body.value){body.value.replaceChildren(node);node.dataset.moduleLayer='true';node.hidden=false;emit('mounted',node);}
},{immediate:true});
</script>
<template>
  <PlatformDetailDrawer :open="Boolean(node)" :suspended="suspended" labelled-by="procurement-module-record-title" @close="emit('close')">
    <div class="procurement-modules module-layer-content" :class="{'workshop-module':workshop}">
      <header class="pm-drawer-header"><span class="module-drawer-icon"><FileText :size="20"/></span><h2 id="procurement-module-record-title">{{ title }}</h2><button type="button" class="pm-icon-button" aria-label="关闭记录详情" @click="emit('close')"><X :size="19"/></button></header>
      <ProcurementLoadingState v-if="busy" variant="inline" label="正在处理记录…" :request-key="title" submission />
      <div ref="body" class="module-record-body" :inert="busy?true:undefined" :aria-busy="busy" />
    </div>
  </PlatformDetailDrawer>
</template>
