<script setup>
import { computed, ref, watch } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import { apiGet } from '../../api';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
const props = defineProps({ task: Object, draft: Object, disabled: Boolean });
const lines = ref([]), error = ref('');
const isCommerce = computed(() => props.task?.server?.demand?.sourceApp === 'production-order-new');
watch(() => props.task?.id, async () => {
  if (!isCommerce.value) return;
  try { lines.value = (await apiGet(`/api/procurement-management/tasks/${props.task.id}/commerce-source`)).lines; }
  catch (e) { error.value = e.message; }
}, { immediate: true });
function add() { (props.draft.issues ||= []).push({ code: 'SOURCE_CORRECTION', field: '', sourceLineId: null, message: '' }); }
</script>
<template>
  <section v-if="isCommerce" class="pm-intake-card" aria-label="退回明细问题">
    <div class="pm-intake-card-heading">
      <h3>退回明细问题</h3>
      <ProcurementDisabledHint :disabled="disabled" reason="当前无法编辑退回问题">
        <button type="button" class="pm-button" :disabled="disabled" @click="add">新增问题</button>
      </ProcurementDisabledHint>
    </div>
    <p v-if="error" class="pm-form-error" role="alert">{{ error }}</p>
    <ProcurementDisabledHint v-for="(issue,index) in draft.issues || []" :key="index" :disabled="disabled"
      reason="当前无法编辑退回问题" as="div" region>
      <div class="commerce-issue">
        <PlatformSearchSelect :model-value="issue.sourceLineId || 'order'" :disabled="disabled" :options="[{value:'order',label:'整单'},...lines.map(row=>({value:row.sourceLineId,label:row.itemName}))]" :aria-label="`第${index+1}项问题对应产品`" @update:model-value="issue.sourceLineId=$event==='order'?null:$event" />
        <input v-model="issue.field" :disabled="disabled" maxlength="255" :aria-label="`第${index+1}项问题字段`" placeholder="字段（可选）" />
        <input v-model="issue.message" :disabled="disabled" maxlength="500" :aria-label="`第${index+1}项问题说明`" placeholder="填写问题与修改要求" />
        <button type="button" class="pm-button" :disabled="disabled" :aria-label="`删除第${index+1}项问题`" @click="draft.issues.splice(index,1)">删除</button>
      </div>
    </ProcurementDisabledHint>
  </section>
</template>
<style scoped>.commerce-issue{display:grid;grid-template-columns:180px 120px 1fr auto;gap:8px;margin:8px 0}.commerce-issue input{min-width:0;border:1px solid #cbd5e1;border-radius:5px;padding:7px}</style>
