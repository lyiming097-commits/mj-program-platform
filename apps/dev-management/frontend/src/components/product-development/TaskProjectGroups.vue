<script setup>
import { useId } from "vue";
import TaskManagementTable from "./TaskManagementTable.vue";

defineProps({
  groups: { type: Array, required: true },
  tableBindings: { type: Object, required: true },
  isCollapsed: { type: Function, required: true },
  captionPrefix: { type: String, required: true },
});
const emit = defineEmits([
  "toggle-group", "delete-task", "open-title", "open-detail", "open-project", "open-progress",
  "toggle-complete", "update-field", "update-owner",
]);
const tableListeners = Object.fromEntries([
  "delete-task", "open-title", "open-detail", "open-project", "open-progress",
  "toggle-complete", "update-field", "update-owner",
].map((event) => [event, (...args) => emit(event, ...args)]));
const instanceId = useId();
const panelId = (group) => `${instanceId}-${encodeURIComponent(group.key)}`;
</script>

<template>
  <div class="pd-task-nested-groups pd-task-project-groups">
    <section v-for="project in groups" :key="project.key" class="pd-task-owner-group pd-task-project-group" :data-task-group-key="project.key">
      <button type="button" class="pd-task-owner-head" :aria-expanded="!isCollapsed(project.key)" :aria-controls="panelId(project)"
        :aria-label="`${captionPrefix}，项目：${project.sequenceNo}. ${project.label}，${project.items.length} 个任务，${project.openCount} 个未完成`"
        @click="emit('toggle-group', project.key)">
        <span class="pd-task-owner-title"><strong>{{ project.sequenceNo }}. {{ project.label }}</strong><i>{{ isCollapsed(project.key) ? "展开" : "收起" }}</i><span class="pd-task-owner-summary">项目 · {{ project.items.length }} 个任务 · {{ project.openCount }} 个未完成</span></span>
      </button>
      <div :id="panelId(project)" :hidden="isCollapsed(project.key)">
        <TaskManagementTable v-if="!isCollapsed(project.key)" v-bind="tableBindings" :tasks="project.items"
          :caption="`${captionPrefix} ${project.sequenceNo}. ${project.label}任务列表`" v-on="tableListeners" />
      </div>
    </section>
  </div>
</template>

<style scoped src="./task-group-styles.css"></style>
<style scoped>
.pd-task-project-groups { min-width: 0; }
.pd-task-project-groups .pd-task-owner-group { min-width: 0; }
.pd-task-project-groups .pd-task-owner-title { flex-wrap: wrap; }
.pd-task-project-groups .pd-task-owner-title strong { min-width: 0; overflow-wrap: anywhere; }
.pd-task-project-groups .pd-task-owner-summary { white-space: normal; }
.pd-task-project-groups .pd-task-owner-head:focus-visible { outline: 2px solid #246bfe; outline-offset: -2px; }
</style>
