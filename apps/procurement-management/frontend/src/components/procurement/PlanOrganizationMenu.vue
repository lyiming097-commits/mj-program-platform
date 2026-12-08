<script setup>
import { computed, ref, useId } from "vue";
import { ArrowDownUp, Check, ChevronDown } from "@lucide/vue";
import { useRangeFilterPopover } from "../../composables/useRangeFilterPopover.js";
import { PLAN_GROUP_OPTIONS, PLAN_SORT_OPTIONS } from "../../domain/purchase-plan.js";

const props = defineProps({ group: String, sort: String });
const emit = defineEmits(["update:group", "update:sort"]);
const root = ref(null), panel = ref(null), trigger = ref(null);
const id = useId(), triggerId = `${id}-plan-organization-trigger`, panelId = `${id}-plan-organization-panel`;
const sections = computed(() => [
  { key: "group", label: "分组方式", value: props.group, options: PLAN_GROUP_OPTIONS },
  { key: "sort", label: "排序方式", value: props.sort, options: PLAN_SORT_OPTIONS },
]);
const summary = computed(() => sections.value.map(section => section.options.find(option => option.value === section.value)?.label).join(" · "));
const { open, position, toggle, close } = useRangeFilterPopover({
  root, panel, trigger, disabled: () => false, reset: () => {},
});
function select(key, value) {
  emit(`update:${key}`, value);
  close(true);
}
function navigate(event) {
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  const items = [...panel.value.querySelectorAll('[role="menuitemradio"]')];
  const index = items.indexOf(document.activeElement);
  const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1
    : (index + (event.key === "ArrowUp" ? -1 : 1) + items.length) % items.length;
  items[next]?.focus();
}
</script>

<template>
  <div ref="root" class="pm-plan-organization-menu">
    <button :id="triggerId" ref="trigger" type="button" class="pm-button pm-small"
      :class="{ 'pm-filter-active': group || sort !== 'risk' }" :title="summary"
      aria-label="分组与排序" aria-haspopup="menu" :aria-controls="panelId" :aria-expanded="open"
      @click="toggle" @keydown.down.prevent="!open && toggle()">
      <ArrowDownUp :size="14" />分组与排序<ChevronDown :size="14" />
    </button>
    <Teleport to="body">
      <section v-if="open" :id="panelId" ref="panel" class="pm-range-filter-panel pm-plan-menu-panel"
        :style="position" role="menu" aria-label="采购计划分组与排序" :data-platform-picker-trigger="triggerId" @keydown="navigate">
        <div v-for="section in sections" :key="section.key" class="pm-plan-menu-section" role="group" :aria-label="section.label">
          <strong>{{ section.label }}</strong>
          <button v-for="option in section.options" :key="option.value" type="button" role="menuitemradio" tabindex="-1"
            :aria-checked="section.value === option.value" @click="select(section.key, option.value)">
            <Check :size="14" :style="{ visibility: section.value === option.value ? 'visible' : 'hidden' }" />
            <span>{{ option.label }}</span>
          </button>
        </div>
      </section>
    </Teleport>
  </div>
</template>

<style scoped src="./filter-popover.css"></style>
<style scoped>
.pm-plan-organization-menu { display: inline-flex; }
.pm-plan-menu-panel { padding: 6px; }
.pm-plan-menu-section + .pm-plan-menu-section { margin-top: 6px; padding-top: 6px; border-top: 1px solid var(--mj-border); }
.pm-plan-menu-section > strong { display: block; padding: 5px 8px; color: var(--mj-muted); font-size: 12px; font-weight: 500; }
.pm-plan-menu-section > button { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 32px; padding: 5px 8px; border: 0; border-radius: 6px; background: transparent; color: var(--mj-body); font: inherit; text-align: left; cursor: pointer; }
.pm-plan-menu-section > button:hover, .pm-plan-menu-section > button:focus-visible { background: var(--mj-surface-soft); outline: 2px solid var(--mj-primary); outline-offset: -2px; }
.pm-plan-menu-section > button[aria-checked="true"] { background: var(--mj-primary-soft); color: var(--mj-primary); }
</style>
