<script setup>
defineProps({ filters: { type: Object, required: true } });
const emit = defineEmits(["change"]);
</script>

<template>
  <div class="task-personal-filters" data-ai-surface="task.personal.filters"
    @pointerdown.stop @click.stop @dblclick.stop @contextmenu.stop.prevent @keydown.stop>
    <div class="task-personal-filter-row" role="group" :aria-label="`${filters.label || '我的任务'}状态筛选`">
      <span class="task-personal-filter-label" aria-hidden="true">状态</span>
      <button v-for="option in filters.statuses" :key="option.value" type="button"
        :aria-pressed="filters.status === option.value"
        :aria-label="`${option.label}，${option.count}项任务`" :data-personal-task-status="option.value"
        @click="emit('change', { status: option.value })">
        <span>{{ option.label }}</span><span class="task-personal-filter-count" aria-hidden="true">{{ option.count > 999 ? '999+' : option.count }}</span>
      </button>
    </div>
  </div>
</template>
