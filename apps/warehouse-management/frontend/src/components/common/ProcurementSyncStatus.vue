<script setup>
import WarehouseTime from './WarehouseTime.vue';
defineProps({value:Object});
const sourceLabel={ready:'已同步',pending:'待同步',blocked:'同步阻断',disabled:'已停用'};
const feedbackLabel={sent:'已回传',pending:'待回传',failed:'回传失败，业务结果已保存'};
</script>
<template>
 <section v-if="value" class="wm-drawer-section" aria-label="采购协同状态">
  <h3>采购协同</h3>
  <p>来源：{{sourceLabel[value.sourceStatus]||value.sourceStatus}} · 仓储事实：{{feedbackLabel[value.feedbackStatus]||value.feedbackStatus}}</p>
  <p v-if="value.sourceError||value.feedbackError" class="wm-form-error" role="alert">{{value.sourceError||value.feedbackError}}</p>
  <p>最近来源同步：<WarehouseTime :value="value.lastSourceSyncedAt||''" />；最近回传：<WarehouseTime :value="value.lastFeedbackAt||''" /></p>
 </section>
</template>
