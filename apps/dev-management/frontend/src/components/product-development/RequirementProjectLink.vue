<script setup>
import { computed } from "vue";
import { buildProjectDetailUrl, PROJECTS_PATH } from "./project-detail-share";

const props = defineProps({
  project: { type: Object, required: true },
  enabled: { type: Boolean, default: true },
  disabled: { type: Boolean, default: false },
});
const emit = defineEmits(["open-project"]);
const linkEnabled = computed(() => props.enabled && /^[1-9]\d*$/.test(String(props.project.id ?? "")));
const href = computed(() => buildProjectDetailUrl({
  currentUrl: new URL(PROJECTS_PATH, window.location.origin).href,
  projectId: props.project.id,
}));

function openProject(event) {
  if (props.disabled) { event.preventDefault(); return; }
  if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  emit("open-project", props.project);
}
</script>

<template>
  <a v-if="linkEnabled" class="requirement-project-link" :href="disabled ? undefined : href"
    :aria-label="`查看项目：${project.name || '未命名项目'}`" :aria-disabled="disabled || undefined"
    @click="openProject"><slot /></a>
  <span v-else class="requirement-project-label"><slot /></span>
</template>

<style scoped>
.requirement-project-link { display: grid; min-width: 0; gap: 7px; color: inherit; text-decoration: none; border-radius: 4px; }
.requirement-project-link:not([aria-disabled]):hover :deep(strong) { color: #2563eb; text-decoration: underline; }
.requirement-project-link:focus-visible { outline: 2px solid #2563eb; outline-offset: 3px; }
.requirement-project-link[aria-disabled] { cursor: wait; }
.requirement-project-label { display: contents; }
</style>
