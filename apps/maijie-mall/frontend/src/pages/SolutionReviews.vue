<script setup>
import ProjectWorkspaceTabs from '../components/ProjectWorkspaceTabs.vue'
import SolutionReviewQueue from '../components/solution/SolutionReviewQueue.vue'
</script>

<template>
  <div class="solution-reviews-page">
    <ProjectWorkspaceTabs />
    <SolutionReviewQueue />
  </div>
</template>

<style scoped>
.solution-reviews-page {
  width: 100%;
  height: calc(100vh - 84px);
  min-height: 560px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow: hidden;
  background: transparent;
}
</style>
