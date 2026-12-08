<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
defineProps({page:Number,totalPages:Number,loading:Boolean});
defineEmits(['change']);
</script>
<template>
  <div class="pm-supply-pagination">
    <slot />
    <ProcurementDisabledHint :disabled="page <= 1 || loading" :reason="loading ? '正在加载，请稍候。' : '当前已是第一页。'"><button class="pm-button pm-small" type="button" :disabled="page <= 1 || loading" @click="$emit('change',page-1)">上一页</button></ProcurementDisabledHint>
    <span>{{page}} / {{totalPages}}</span>
    <ProcurementDisabledHint :disabled="page >= totalPages || loading" :reason="loading ? '正在加载，请稍候。' : '当前已是最后一页。'"><button class="pm-button pm-small" type="button" :disabled="page >= totalPages || loading" @click="$emit('change',page+1)">下一页</button></ProcurementDisabledHint>
  </div>
</template>
