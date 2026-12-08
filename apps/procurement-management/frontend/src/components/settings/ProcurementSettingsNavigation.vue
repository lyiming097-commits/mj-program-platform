<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import { nextTick } from 'vue';

const props = defineProps({
  groups: { type: Array, required: true },
  activeGroup: { type: Object, required: true },
  activeTab: { type: String, required: true },
  disabled: Boolean,
  changedTabs: { type: Array, default: () => [] },
});
const emit = defineEmits(['select-group', 'select-tab']);

function select(level, id) {
  if (!props.disabled) emit(level === 'group' ? 'select-group' : 'select-tab', id);
}

async function keydown(event, level) {
  if (props.disabled || event.altKey || event.ctrlKey || event.metaKey) return;
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  const buttons = [...event.currentTarget.querySelectorAll('[role="tab"]')];
  const current = buttons.indexOf(event.target.closest('[role="tab"]'));
  if (current < 0) return;
  event.preventDefault();
  const index = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1
    : (current + (event.key === 'ArrowLeft' ? -1 : 1) + buttons.length) % buttons.length;
  const items = level === 'group' ? props.groups : props.activeGroup.tabs;
  const id = items[index].id;
  select(level, id);
  await nextTick();
  const selected = level === 'group' ? props.activeGroup.id : props.activeTab;
  if (selected === id) buttons[index]?.focus({ preventScroll: true });
}
</script>

<template>
  <nav class="procurement-settings-navigation procurement-settings-desktop-directory" aria-label="采购设置目录">
    <div class="procurement-settings-category-nav" role="tablist" aria-label="采购设置分类" @keydown="keydown($event, 'group')">
      <ProcurementDisabledHint v-for="group in groups" :key="group.id" :disabled="disabled" reason="正在加载或保存采购设置，请稍候再切换。"><button
        :id="`pm-settings-group-${group.id}`"
        type="button" role="tab" :aria-selected="activeGroup.id === group.id"
        aria-controls="pm-settings-content" :tabindex="activeGroup.id === group.id ? 0 : -1"
        :class="{ active: activeGroup.id === group.id }" :disabled="disabled"
        @click="select('group', group.id)"
      >{{ group.label }}<span v-if="group.tabs.some(tab => changedTabs.includes(tab.id))" class="procurement-settings-dirty-dot" aria-label="有未保存修改" /></button></ProcurementDisabledHint>
    </div>
    <div v-if="activeGroup.tabs.length > 1" class="procurement-settings-subnav" role="tablist" :aria-label="`${activeGroup.label}设置项`" @keydown="keydown($event, 'tab')">
      <ProcurementDisabledHint v-for="tab in activeGroup.tabs" :key="tab.id" :disabled="disabled" reason="正在加载或保存采购设置，请稍候再切换。"><button
        :id="`pm-settings-tab-${tab.id}`"
        type="button" role="tab" :aria-selected="activeTab === tab.id"
        aria-controls="pm-settings-content" :tabindex="activeTab === tab.id ? 0 : -1"
        :class="{ active: activeTab === tab.id }" :disabled="disabled"
        @click="select('tab', tab.id)"
      >{{ tab.label }}<span v-if="changedTabs.includes(tab.id)" class="procurement-settings-dirty-dot" aria-label="有未保存修改" /></button></ProcurementDisabledHint>
    </div>
  </nav>
</template>
