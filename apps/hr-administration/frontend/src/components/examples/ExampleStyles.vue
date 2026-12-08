<script setup>
import { nextTick, ref } from "vue";

import ExampleFields from "@/components/examples/ExampleFields.vue";
import ExampleTable from "@/components/examples/ExampleTable.vue";
import UnsavedChangesDialog from "@/components/UnsavedChangesDialog.vue";

const props = defineProps({ suspended: { type: Boolean, default: false } });
const emit = defineEmits(["dirty-change", "busy-change"]);
const activeExample = ref(null);
const dirty = ref(false);
const busy = ref(false);
const pendingTab = ref("");

function updateDirty(value) { dirty.value = value; emit("dirty-change", value); }
function updateBusy(value) { busy.value = value; emit("busy-change", value); }
function selectTab(id) {
  if (id === activeTabId.value || busy.value) return;
  if (dirty.value) { pendingTab.value = id; return; }
  activeTabId.value = id;
}
function discard() { activeExample.value?.discard(); updateDirty(false); }
function discardAndSwitch() {
  discard();
  activeTabId.value = pendingTab.value;
  pendingTab.value = "";
}
async function handleTabKey(event, index) {
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const next = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
  selectTab(tabs[next].id);
  await nextTick();
  if (!pendingTab.value) document.getElementById(`example-tab-${activeTabId.value}`)?.focus();
}
defineExpose({ discard });

const tabs = [
  { id: "table", label: "示例表格" },
  { id: "fields", label: "示例字段" },
];
const activeTabId = ref(tabs[0].id);
</script>

<template>
  <div class="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
    <div class="shrink-0 border-b border-slate-200 bg-white" role="tablist" aria-label="示例样式">
      <div class="flex gap-2 overflow-x-auto px-3 py-2 sm:px-4">
        <button
          v-for="(tab, index) in tabs"
          :key="tab.id"
          type="button"
          role="tab"
          :id="`example-tab-${tab.id}`"
          :aria-selected="activeTabId === tab.id"
          :aria-controls="`example-panel-${tab.id}`"
          :tabindex="activeTabId === tab.id ? 0 : -1"
          class="inline-flex h-8 shrink-0 items-center rounded-md px-3 text-sm font-medium transition-colors"
          :class="activeTabId === tab.id ? 'bg-slate-900 text-white' : 'bg-slate-100 text-slate-600 hover:bg-slate-200'"
          :disabled="busy"
          @click="selectTab(tab.id)"
          @keydown="handleTabKey($event, index)"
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
      <ExampleTable ref="activeExample" class="h-full" :suspended="props.suspended || Boolean(pendingTab)" @dirty-change="updateDirty" @busy-change="updateBusy" />
    </section>
    <section
      v-else-if="activeTabId === 'fields'"
      id="example-panel-fields"
      class="flex min-h-0 flex-1 flex-col overflow-visible"
      role="tabpanel"
      aria-labelledby="example-tab-fields"
    >
      <ExampleFields ref="activeExample" @dirty-change="updateDirty" />
    </section>
    <UnsavedChangesDialog :open="Boolean(pendingTab)" @cancel="pendingTab = ''" @confirm="discardAndSwitch" />
  </div>
</template>
