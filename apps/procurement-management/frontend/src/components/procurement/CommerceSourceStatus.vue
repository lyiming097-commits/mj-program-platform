<script setup>
import { ref, watch } from 'vue';
import { apiGet } from '../../api';
const props = defineProps({ task: Object });
const data = ref(null), error = ref('');
const status = value => ({ pending: '等待送达商务', sent: '已送达商务', open: '待商务修改', resubmitted: '已重提', resolved: '已解决', superseded: '已被新退回替代', closed: '已关闭' }[value] || value);
let sequence=0;
async function load() {
  const current=++sequence; error.value='';
  try { const result=await apiGet(`/api/procurement-management/tasks/${props.task.id}/commerce-source`); if(current===sequence)data.value=result; }
  catch(e) { if(current===sequence)error.value=e.message; }
}
watch(() => [props.task.id,props.task.server?.version],load,{immediate:true});
</script>
<template>
  <section v-if="error || data?.item?.error || data?.returns?.length" class="pm-intake-card" aria-label="商务来源状态">
    <p v-if="error" role="alert" class="pm-form-error">{{ error }}</p>
    <p v-if="data?.item?.error" class="pm-form-error">{{ data.item.error.message }}</p>
    <details v-if="data?.returns?.length">
      <summary>退回及送达记录</summary>
      <div v-for="row in data.returns" :key="row.returnId" class="commerce-return">
        <strong>{{ status(row.status) }} · {{ status(row.deliveryStatus) }}</strong>
        <p>{{ row.reason }}</p>
        <ul><li v-for="(issue,index) in row.issues" :key="index">{{ issue.message }}</li></ul>
      </div>
    </details>
  </section>
</template>
<style scoped>.commerce-return{padding:10px 0;border-top:1px solid #e2e8f0}summary{cursor:pointer;padding:8px 0}</style>
