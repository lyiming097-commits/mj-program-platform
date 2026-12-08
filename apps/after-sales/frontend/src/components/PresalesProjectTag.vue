<script setup>
defineProps({ label: { type: String, default: "" }, kind: { type: String, default: "nature" }, value: { type: String, default: "" } });
</script>

<template>
  <span class="as-presales-project-tag" :data-kind="kind" :data-value="value || label">{{ label }}</span>
</template>

<style scoped>
.as-presales-project-tag { display: inline-block; max-width: 100%; border-radius: 4px; background: var(--as-project-tag-bg, var(--as-soft)); padding: 3px 8px; color: var(--as-project-tag-text, var(--as-muted)); font-size: 12px; font-weight: 400; line-height: 18px; overflow-wrap: anywhere; vertical-align: middle; }
[data-kind="nature"] { --as-project-tag-bg: #e7f0ff; --as-project-tag-text: var(--as-primary); }
[data-kind="stage"], [data-kind="status"], [data-kind="priority"] { white-space: nowrap; }
[data-kind="stage"][data-value="方案渗透"] { --as-project-tag-bg: #f1eaff; --as-project-tag-text: #7c3aed; }
[data-kind="stage"][data-value="标前准备"] { --as-project-tag-bg: #fff2dc; --as-project-tag-text: #b45309; }
[data-kind="stage"][data-value="挂网投标"], [data-kind="status"][data-value="in_progress"], [data-kind="status"][data-value="completed"] { --as-project-tag-bg: #e4f7eb; --as-project-tag-text: #15803d; }
[data-kind="stage"][data-value="中标待签"] { --as-project-tag-bg: #e0f2fe; --as-project-tag-text: #0369a1; }
[data-kind="stage"][data-value="待审合同"], [data-kind="status"][data-value="pending_review"] { --as-project-tag-bg: #fff2dc; --as-project-tag-text: #b45309; }
[data-kind="stage"][data-value="已签合同"] { --as-project-tag-bg: #e7f0ff; --as-project-tag-text: var(--as-primary); }
[data-kind="priority"][data-value="critical"], [data-kind="priority"][data-value="urgent"], [data-kind="status"][data-value="rejected"] { --as-project-tag-bg: #fff1f2; --as-project-tag-text: #b42318; }
</style>
