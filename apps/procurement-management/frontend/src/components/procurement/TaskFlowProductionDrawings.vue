<script setup>
import { onMounted, ref } from 'vue';
import BusinessDialog from './BusinessDialog.vue';
import TaskFlowFiles from './TaskFlowFiles.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { createWorkshopGateway } from '../../data/workshop-gateway.js';

const props = defineProps({ task: Object, part: Object, suspended: Boolean });
const emit = defineEmits(['close']);
const drawings = ref([]), busy = ref(false), error = ref('');
const gateway = createWorkshopGateway();
async function load() {
  busy.value = true; error.value = '';
  try {
    const lists = await Promise.all((props.part.execution?.productionOrderIds || []).map(objectId =>
      gateway.all('attachments', { objectType: 'production', objectId })));
    drawings.value = [...new Map(lists.flat().map(file => [file.id, file])).values()];
  } catch (cause) { error.value = cause.message; }
  finally { busy.value = false; }
}
onMounted(load);
</script>
<template>
  <BusinessDialog open title="图纸与附件" :subtitle="`${part.name} · ${part.code}`" :suspended="suspended" :busy="busy" wide @close="emit('close')">
    <div class="pm-dialog-body">
      <p v-if="error" role="alert" class="pm-inline-warning">{{error}} <button class="pm-link" type="button" @click="load">重试</button></p>
      <p v-if="busy" class="pm-muted">正在读取车间执行记录…</p>
      <section class="pm-info-section"><h3>生产单图纸与附件</h3><TaskFlowFiles :files="drawings"/><p v-if="!drawings.length&&!busy" class="pm-muted">该零部件的生产单尚未关联图纸或 CAD 附件。</p></section>
      <section v-if="task.source?.attachments?.length" class="pm-info-section"><h3>来源单附件</h3><TaskFlowFiles :files="task.source.attachments"/></section>
    </div>
    <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" reason="正在读取附件，请稍候。"><button class="pm-button" type="button" :disabled="busy" @click="emit('close')">关闭</button></ProcurementDisabledHint></footer>
  </BusinessDialog>
</template>
