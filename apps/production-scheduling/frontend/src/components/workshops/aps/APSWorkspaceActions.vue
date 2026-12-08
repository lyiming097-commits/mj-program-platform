<script setup>
import {RefreshCw,Plus} from '@lucide/vue';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import SchedulingIntegrationState from '../../common/SchedulingIntegrationState.vue';
defineProps({view:String,loading:Boolean,busy:Boolean});
const emit=defineEmits(['refresh','new-plan']);
</script>
<template>
 <div class="aps-actions aps-workspace-actions" role="group" aria-label="视图操作">
  <SchedulingIntegrationState/>
  <ProcurementDisabledHint :disabled="loading||busy" reason="正在读取或提交数据，请稍候再操作。">
   <button type="button" class="pm-button" :disabled="loading||busy" @click="emit('refresh')"><RefreshCw :size="14"/>刷新</button>
  </ProcurementDisabledHint>
  <ProcurementDisabledHint v-if="['gantt','plans'].includes(view)" :disabled="busy" reason="正在读取或提交数据，请稍候再操作。">
   <button type="button" class="pm-button pm-primary" :disabled="busy" @click="emit('new-plan')"><Plus :size="15"/>新建排程方案</button>
  </ProcurementDisabledHint>
 </div>
</template>
