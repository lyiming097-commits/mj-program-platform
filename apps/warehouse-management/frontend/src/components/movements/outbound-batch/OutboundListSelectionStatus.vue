<script setup>
defineProps({ selection: { type: Object, required: true } });
</script>

<template>
  <span v-if="selection.selected.value.length && selection.selectedCandidates.value.length !== selection.selected.value.length" class="wm-scope-readonly">本阶段关联 {{ selection.selectedCandidates.value.length }} 张办理单据</span>
  <span v-if="selection.checking.value" class="wm-scope-readonly" role="status">正在核对办理条件…</span>
  <span v-if="selection.error.value" class="wm-form-error" role="alert">{{ selection.error.value }} <button type="button" class="wm-link-button" @click="selection.reload">重新加载办理条件</button></span>
</template>
