<script setup>
import { computed } from "vue";
import { ChevronRight } from "@lucide/vue";

const props = defineProps({
  groups: { type: Array, default: () => [] },
  expanded: Boolean,
});

defineEmits(["open"]);

const labels = computed(() => props.groups.map(group => group.name || "未命名选配组"));
</script>

<template>
  <button
    type="button"
    class="col-span-2 flex h-9 w-full min-w-0 items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-left text-xs hover:border-blue-200 hover:bg-blue-50/50 focus-visible:outline-2 focus-visible:outline-blue-500"
    aria-label="选配件"
    aria-haspopup="dialog"
    :aria-expanded="expanded"
    :title="labels.join('、')"
    @click="$emit('open', $event.currentTarget)"
  >
    <span class="shrink-0 text-xs font-semibold text-slate-600">选配件</span>
    <span v-if="labels.length" class="flex min-w-0 flex-1 items-center gap-1.5 overflow-hidden">
      <span
        v-for="(label, index) in labels"
        :key="index"
        class="max-w-full shrink-0 truncate rounded border border-blue-100 bg-blue-50 px-2 py-0.5 text-xs font-semibold text-blue-700"
      >{{ label }}</span>
    </span>
    <span v-else class="min-w-0 flex-1 text-xs text-slate-500">暂无选配件</span>
    <ChevronRight aria-hidden="true" class="h-4 w-4 shrink-0 text-slate-500" />
  </button>
</template>
