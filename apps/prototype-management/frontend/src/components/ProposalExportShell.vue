<script setup>
import { useId } from 'vue';
import { X } from '@lucide/vue';
import ProposalDetailDialog from './ProposalDetailDialog.vue';
const props=defineProps({title:String,busy:Boolean,suspended:Boolean,error:String});
defineEmits(['close']);
const id=useId();
</script>
<template>
  <ProposalDetailDialog open :labelled-by="id" :suspended="suspended" :close-on-escape="!busy" :close-on-backdrop="!busy" @close="$emit('close')">
    <header class="prototype-drawer-header proposal-detail-header" data-record-variant="proposal-export">
      <div class="proposal-detail-heading"><h2 :id="id">{{title}}</h2></div>
      <button type="button" class="prototype-button icon" aria-label="关闭标注导出" :disabled="busy" @click="$emit('close')"><X :size="20" aria-hidden="true"/></button>
    </header>
    <div class="prototype-drawer-body proposal-detail-body" :inert="busy||undefined"><slot/></div>
    <div v-if="error" class="prototype-form-error proposal-export-error" role="alert">{{error}}</div>
    <div class="proposal-detail-task-host" data-proposal-task-host/>
    <footer class="prototype-drawer-footer"><slot name="footer"/></footer>
  </ProposalDetailDialog>
</template>
<style scoped>
.proposal-export-error { flex-shrink: 0; margin: 0; padding: 10px 20px; border-top: 1px solid var(--mj-border); background: var(--mj-danger-soft, #fef2f2); color: var(--mj-danger, #dc2626); font-size: 13px; overflow-wrap: anywhere; }
</style>
