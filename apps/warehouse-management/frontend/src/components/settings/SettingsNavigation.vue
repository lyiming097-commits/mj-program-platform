<script setup>
import WarehouseDisabledHint from '@/components/common/WarehouseDisabledHint.vue';
import { nextTick } from "vue";
import WarehouseTabs from "@/components/common/WarehouseTabs.vue";

const props = defineProps({
  groups: { type: Array, required: true },
  activeGroup: { type: Object, required: true },
  activeGroupId: { type: String, required: true },
  activeTabId: { type: String, required: true },
  disabled: Boolean,
  disabledReason: { type: String, default: "" },
});

const emit = defineEmits(["select-group", "select-tab"]);

function select(level, id) {
  if (!props.disabled) emit(level === "group" ? "select-group" : "select-tab", id);
}

async function keydown(event, level) {
  if (props.disabled || event.altKey || event.ctrlKey || event.metaKey) return;
  if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
  const tabs = [...event.currentTarget.querySelectorAll('[role="tab"]')];
  const current = tabs.indexOf(event.target.closest('[role="tab"]'));
  if (current < 0) return;
  event.preventDefault();
  const index = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1
    : (current + (event.key === "ArrowLeft" ? -1 : 1) + tabs.length) % tabs.length;
  const items = level === "group" ? props.groups : props.activeGroup.tabs;
  const id = items[index].id;
  select(level, id);
  await nextTick();
  // Unsaved settings can reject navigation; keep focus on the original tab.
  if ((level === "group" ? props.activeGroupId : props.activeTabId) === id) {
    tabs[index]?.focus({ preventScroll: true });
  }
}
</script>

<template>
  <div class="wm-settings-navigation">
    <div class="wm-settings-category-bar">
      <WarehouseDisabledHint :disabled="disabled" :reason="disabledReason" label="设置分类导航" region><div class="wm-settings-category-tabs" :inert="disabled ? true : undefined" @keydown="keydown($event, 'group')">
        <WarehouseTabs
          :items="groups"
          :model-value="activeGroupId"
          label="参数分类"
          @update:model-value="select('group', $event)"
        />
      </div></WarehouseDisabledHint>
      <slot name="overview-toggle" />
    </div>
    <WarehouseDisabledHint v-if="activeGroup.tabs.length > 1" :disabled="disabled" :reason="disabledReason" label="设置子标签" region><WarehouseTabs
      class="wm-settings-subtabs"
      :inert="disabled ? true : undefined"
      :items="activeGroup.tabs"
      :model-value="activeTabId"
      :label="`${activeGroup.label}参数项`"
      @keydown="keydown($event, 'tab')"
      @update:model-value="select('tab', $event)"
    /></WarehouseDisabledHint>
  </div>
</template>
