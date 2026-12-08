<script setup>
defineProps({loading:Boolean,error:String});
defineEmits(['retry']);
</script>
<template>
 <div v-if="error" class="pm-inline-warning" role="alert">列表加载失败：{{error}} <button type="button" class="pm-button pm-small" @click="$emit('retry')">重试列表</button></div>
 <div v-else-if="loading" class="pm-muted pm-workbench-loading" role="status">正在加载当前列表…</div>
</template>
<style scoped>.pm-workbench-loading{padding:10px;}</style>
