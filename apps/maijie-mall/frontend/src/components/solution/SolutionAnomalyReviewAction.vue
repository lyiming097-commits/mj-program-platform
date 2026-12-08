<script setup>
import { ref } from 'vue'
import SolutionAnomalyReviewDialog from './SolutionAnomalyReviewDialog.vue'

defineProps({ solutionId: [Number, String], dirty: Boolean })
const open = ref(false)
</script>

<template>
  <span class="solution-anomaly-action" title="查看或修改已保存版本的异常说明，无需新建版本">
    <el-button @click="open = true">异常审核</el-button>
    <SolutionAnomalyReviewDialog v-model="open" :solution-id="solutionId" :has-working-draft="dirty" />
  </span>
</template>

<style scoped>
@media (max-width: 767px) { .solution-anomaly-action { display: none; } }
</style>
