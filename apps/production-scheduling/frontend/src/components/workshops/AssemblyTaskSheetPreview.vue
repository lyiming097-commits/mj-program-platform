<script setup>
import { computed } from 'vue';
import { assemblyTaskSheetMarkup } from '../../domain/assembly-task-sheet-document.js';
import { useHorizontalTablePan } from '../../composables/useHorizontalTablePan.js';

const props = defineProps({ sheet: Object });
const markup = computed(() => assemblyTaskSheetMarkup(props.sheet));
const pan = useHorizontalTablePan(() => true);
</script>

<template>
  <div class="ws-assembly-standard-preview" tabindex="0" role="region" aria-label="装配任务单标准单据预览"
    @pointerdown="pan.start" @pointermove="pan.move" @pointerup="pan.finish" @pointercancel="pan.finish"
    @click.capture="pan.intercept" @keydown="pan.keydown" v-html="markup"/>
</template>

<style src="../../styles/assembly-task-sheet-print.css"></style>
