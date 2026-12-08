<script setup>
defineProps({ revision: Object });
</script>

<template>
  <div v-if="revision?.suggestions?.length || revision?.questions?.length" class="proposal-revision-notes">
    <section v-if="revision.suggestions?.length">
      <h5>AI 修改建议（待确认）</h5>
      <ul><li v-for="(text, index) in revision.suggestions" :key="index">{{ text }}</li></ul>
    </section>
    <section v-if="revision.questions?.length">
      <h5>待确认事项</h5>
      <ul><li v-for="(text, index) in revision.questions" :key="index">{{ text }}</li></ul>
    </section>
  </div>
</template>

<style scoped>
.proposal-revision-notes { color: var(--mj-muted, #64748b); margin-block: 8px; overflow-wrap: anywhere; }
.proposal-revision-notes h5 { margin: 8px 0 4px; font-size: 13px; color: var(--mj-text, #0f172a); }
.proposal-revision-notes ul { margin: 0; padding-inline-start: 20px; list-style: disc; }
.proposal-revision-notes li { white-space: pre-wrap; }
</style>
