<script setup>
import { computed, onBeforeUnmount, ref, useId } from "vue";
import { PlatformPickerFrame } from "@platform-ui";
import { TASK_WORKFLOW_DISPLAY_STATES as states } from "@/taskWorkflow";

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  excludeUnassigned: Boolean,
});
const emit = defineEmits(["update:modelValue"]);
const trigger = ref(null);
const menu = ref(null);
const open = ref(false);
const position = ref({});
const menuId = `task-status-filter-${useId()}`;
const selectable = computed(() => states.filter(state => !props.excludeUnassigned || state.value !== "unassigned"));
const selected = computed(() => selectable.value.filter(state => props.modelValue.includes(state.value)));
const allSelected = computed(() => selected.value.length === selectable.value.length);
const selectedValues = computed({
  get: () => selected.value.map(state => state.value),
  set: values => emit("update:modelValue", values),
});

function updatePosition() {
  const rect = trigger.value?.getBoundingClientRect();
  if (!rect) return;
  const margin = 8, gap = 6;
  const width = Math.min(176, window.innerWidth - margin * 2);
  const below = window.innerHeight - rect.bottom - gap - margin;
  const above = rect.top - gap - margin;
  const showBelow = below >= Math.min(400, menu.value?.scrollHeight || 400) || below >= above;
  position.value = {
    width: `${width}px`,
    left: `${Math.max(margin, Math.min(rect.right - width, window.innerWidth - width - margin))}px`,
    top: showBelow ? `${rect.bottom + gap}px` : "auto",
    bottom: showBelow ? "auto" : `${window.innerHeight - rect.top + gap}px`,
    maxHeight: `${Math.max(0, Math.min(400, showBelow ? below : above))}px`,
  };
}

function closeMenu(refocus = false) {
  menu.value?.hidePopover();
  if (refocus) trigger.value?.focus({ preventScroll: true });
}
function openMenu(focusFirst = false) {
  updatePosition();
  menu.value?.showPopover();
  if (focusFirst) menu.value?.querySelector("input:not(:disabled)")?.focus({ preventScroll: true });
}
function outsideFocus(event) {
  if (!menu.value?.contains(event.target) && event.target !== trigger.value) closeMenu();
}
function toggleListeners(enabled) {
  const method = enabled ? "addEventListener" : "removeEventListener";
  document[method]("focusin", outsideFocus);
  window[method]("resize", updatePosition);
  window[method]("scroll", updatePosition, true);
}
function beforeToggle(event) {
  open.value = event.newState === "open";
  toggleListeners(open.value);
}
function onMenuKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopPropagation();
    closeMenu(true);
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
  event.preventDefault();
  event.stopPropagation();
  const inputs = [...menu.value.querySelectorAll("input:not(:disabled)")];
  const current = inputs.indexOf(document.activeElement);
  const next = event.key === "Home" ? 0 : event.key === "End" ? inputs.length - 1
    : (current + (event.key === "ArrowDown" ? 1 : -1) + inputs.length) % inputs.length;
  inputs[next]?.focus();
}
onBeforeUnmount(() => toggleListeners(false));
</script>

<template>
  <div class="task-workflow-filter" data-ai-field="task.mindmap.workflow-filter" data-no-drag>
    <PlatformPickerFrame size="compact" chevron :expanded="open">
      <button ref="trigger" type="button" class="platform-picker-trigger"
        :aria-expanded="open" :aria-controls="menuId" aria-haspopup="dialog" :popovertarget="menuId"
        data-ai-action="task.mindmap.workflow-filter.toggle"
        @click="updatePosition" @keydown.down.prevent.stop="openMenu(true)"
        @keydown.esc.prevent.stop="closeMenu(true)">
        状态选择（{{ selected.length }}）
      </button>
    </PlatformPickerFrame>
    <div :id="menuId" ref="menu" popover="auto" role="dialog" aria-label="状态选择"
      class="task-workflow-filter-menu" :style="position" data-no-drag
      @beforetoggle="beforeToggle" @keydown="onMenuKeydown" @wheel.stop>
      <fieldset>
        <legend class="sr-only">任务阶段筛选</legend>
        <label class="task-workflow-filter-option is-all">
          <input type="checkbox" :checked="allSelected" :indeterminate="selected.length > 0 && !allSelected"
            aria-label="全选任务阶段" data-ai-action="task.mindmap.workflow-filter.all"
            @change="emit('update:modelValue', $event.currentTarget.checked ? selectable.map(state => state.value) : [])" />
          <span>全选</span>
        </label>
        <label v-for="state in states" :key="state.value" class="task-workflow-filter-option"
          :class="[`is-${state.cardTone}`, { 'is-checked': selectedValues.includes(state.value), 'is-disabled': excludeUnassigned && state.value === 'unassigned' }]">
          <input v-model="selectedValues" type="checkbox" :value="state.value"
            :disabled="excludeUnassigned && state.value === 'unassigned'"
            :data-ai-action="`task.mindmap.workflow-filter.${state.value}`" />
          <span>{{ state.label }}</span>
          <i class="task-workflow-filter-color" aria-hidden="true" />
        </label>
      </fieldset>
    </div>
  </div>
</template>

<style scoped>
.task-workflow-filter { width: 148px; max-width: 100%; font-size: 12px; }
.task-workflow-filter-menu { position: fixed; inset: auto; box-sizing: border-box; margin: 0; padding: 5px; border: 1px solid var(--task-border, #e2e8f0); border-radius: 8px; background: #fff; color: var(--task-text, #334155); box-shadow: 0 8px 24px #0f172a1f; overflow-y: auto; overscroll-behavior: contain; }
.task-workflow-filter-menu::backdrop { background: transparent; pointer-events: none; }
.task-workflow-filter-menu fieldset { display: flex; flex-direction: column; gap: 2px; min-inline-size: 0; margin: 0; padding: 0; border: 0; }
.task-workflow-filter-option { --workflow-filter-surface: #f8fafc; --workflow-filter-accent: #64748b; display: flex; align-items: center; gap: 8px; min-height: 30px; padding: 0 8px; border-radius: 4px; color: var(--task-text, #334155); font-size: 12px; line-height: 18px; cursor: pointer; }
.task-workflow-filter-option.is-checked { background: var(--workflow-filter-surface); }
.task-workflow-filter-option:hover:not(.is-disabled) { background: var(--task-primary-soft, #eff6ff); }
.task-workflow-filter-option:focus-within { outline: 2px solid #93c5fd; outline-offset: -2px; }
.task-workflow-filter-option.is-all { margin-bottom: 3px; padding-bottom: 3px; border-bottom: 1px solid var(--task-border, #e2e8f0); border-radius: 0; }
.task-workflow-filter-option.is-disabled { opacity: .45; cursor: not-allowed; }
.task-workflow-filter-option input { width: 13px; height: 13px; flex-shrink: 0; margin: 0; accent-color: var(--task-primary); cursor: inherit; }
.task-workflow-filter-color { width: 7px; height: 7px; flex-shrink: 0; margin-left: auto; border-radius: 50%; background: var(--workflow-filter-accent); }
.is-unassigned { --workflow-filter-surface: var(--task-tree-task-unassigned-surface); --workflow-filter-accent: var(--task-tree-task-unassigned-text); }
.is-pending { --workflow-filter-surface: var(--task-tree-task-pending-surface); --workflow-filter-accent: var(--task-tree-task-pending-accent); }
.is-acceptance { --workflow-filter-surface: var(--task-tree-task-acceptance-surface); --workflow-filter-accent: var(--task-tree-task-acceptance-accent); }
.is-processing { --workflow-filter-surface: var(--task-tree-task-surface); --workflow-filter-accent: var(--task-tree-task-accent); }
.is-completion { --workflow-filter-surface: var(--task-tree-task-completion-surface); --workflow-filter-accent: var(--task-tree-task-completion-accent); }
.is-intervention { --workflow-filter-surface: var(--task-tree-task-intervention-surface); --workflow-filter-accent: var(--task-tree-task-intervention-accent); }
.is-completed { --workflow-filter-surface: var(--task-tree-task-completed-surface); --workflow-filter-accent: var(--task-tree-task-completed-accent); }
.is-abandon { --workflow-filter-surface: var(--task-tree-task-abandon-surface); --workflow-filter-accent: var(--task-tree-task-abandon-accent); }
.is-terminated { --workflow-filter-surface: var(--task-tree-task-terminated-surface); --workflow-filter-accent: var(--task-tree-task-terminated-accent); }
</style>
