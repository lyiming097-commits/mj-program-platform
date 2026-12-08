<script setup>
import { ref } from "vue";

import ExampleTable from "@/components/examples/ExampleTable.vue";

const tabs = [
  { id: "table", label: "示例表格" },
];
const activeTabId = ref(tabs[0].id);
</script>

<template>
  <div class="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
    <div class="shrink-0 border-b border-slate-200 bg-white" role="tablist" aria-label="示例样式">
      <div class="flex gap-2 overflow-x-auto px-3 py-2 sm:px-4">
        <button
          v-for="tab in tabs"
          :key="tab.id"
          type="button"
          role="tab"
          :id="`example-tab-${tab.id}`"
          :aria-selected="activeTabId === tab.id"
          :aria-controls="`example-panel-${tab.id}`"
          :tabindex="activeTabId === tab.id ? 0 : -1"
          class="inline-flex h-8 shrink-0 items-center rounded-md px-3 text-sm font-medium transition-colors"
          :class="activeTabId === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'"
          @click="activeTabId = tab.id"
        >
          {{ tab.label }}
        </button>
      </div>
    </div>

    <section
      v-if="activeTabId === 'table'"
      id="example-panel-table"
      class="min-h-0 flex-1 overflow-hidden p-3 sm:p-4"
      role="tabpanel"
      aria-labelledby="example-tab-table"
    >
      <ExampleTable class="h-full" />
    </section>
  </div>
</template>
