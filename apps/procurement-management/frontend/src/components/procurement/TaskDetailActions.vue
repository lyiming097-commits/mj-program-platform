<script setup>
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { readOnlyReason } from '../../domain/disabled-reasons.js';

import { computed, nextTick, ref, useId, watch } from 'vue';
import { ChevronDown } from '@lucide/vue';
import { canDemand, canReceiveTask, canRequestSourceChange, canReview } from '../../domain/access.js';
import { reviewStatus } from '../../domain/selectors.js';
import { useRangeFilterPopover } from '../../composables/useRangeFilterPopover.js';

const props = defineProps({ task: Object, state: Object, nodeId: String, writable: Boolean, suspended: Boolean });
const emit = defineEmits(['close', 'source', 'action']);
const root = ref(null), panel = ref(null), trigger = ref(null), closeButton = ref(null), primaryButton = ref(null);
const id = useId(), triggerId = `${id}-task-more-trigger`, panelId = `${id}-task-more-menu`;
const primary = computed(() => {
  if (reviewStatus(props.task) === 'pending' && !props.task.receivedAt && !props.task.cancelled && canReview(props.state)) {
    return { kind: 'review', label: '接单审批' };
  }
  return canReceiveTask(props.state, props.task) ? { kind: 'receive', label: '接收产品' } : null;
});
const items = computed(() => [
  { kind: 'source', label: `查看${props.task.sourceType || '销售任务单'}` },
  { kind: 'review', label: '查看审批记录' },
  ...(canRequestSourceChange(props.state, props.task)
    ? [{ kind: 'requestSourceChange', label: '退回来源修改', disabled: !props.writable, separated: true }] : []),
  ...(reviewStatus(props.task) === 'returned'
    ? [{ kind: 'demand', label: '修改来源需求', disabled: !props.writable || !canDemand(props.state), separated: true }] : []),
]);
const { open, position, toggle, close } = useRangeFilterPopover({
  root, panel, trigger, disabled: () => props.suspended, reset: () => {},
});
watch([() => props.task.id, () => props.nodeId, () => props.suspended], () => close());

async function select(item) {
  if (item.disabled || props.suspended) return;
  close(true);
  // The dialog must restore focus to the persistent trigger, not a removed menu item.
  await nextTick();
  if (item.kind === 'source') emit('source');
  else emit('action', item.kind, { taskId: props.task.id });
}
async function openFromKeyboard(event) {
  if (open.value) return;
  await toggle();
  const buttons = panel.value?.querySelectorAll('[role="menuitem"]:not(:disabled)');
  if (event.key === 'ArrowUp') buttons?.[buttons.length - 1]?.focus();
}
async function navigate(event) {
  if (event.key === 'Tab') {
    event.preventDefault();
    close();
    await nextTick();
    (event.shiftKey ? closeButton.value : primaryButton.value || closeButton.value)?.focus();
    return;
  }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
  event.preventDefault();
  const buttons = [...panel.value.querySelectorAll('[role="menuitem"]:not(:disabled)')];
  const index = buttons.indexOf(document.activeElement);
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1
    : (index + (event.key === 'ArrowUp' ? -1 : 1) + buttons.length) % buttons.length;
  buttons[next]?.focus();
}
</script>

<template>
  <button ref="closeButton" type="button" class="pm-button" @click="emit('close')">关闭</button>
  <div ref="root" class="pm-task-more">
    <button :id="triggerId" ref="trigger" type="button" class="pm-button"
      aria-haspopup="menu" :aria-expanded="open" :aria-controls="panelId"
      @click="toggle" @keydown.down.prevent="openFromKeyboard" @keydown.up.prevent="openFromKeyboard">
      更多<ChevronDown :size="14" aria-hidden="true"/>
    </button>
    <Teleport to="body">
      <section v-if="open" :id="panelId" ref="panel" class="pm-range-filter-panel pm-task-more-panel"
        :style="position" role="menu" aria-label="任务详情更多操作" :data-platform-picker-trigger="triggerId" @keydown="navigate">
        <ProcurementDisabledHint v-for="item in items" :key="item.kind" explanation-role="menuitem" :tabindex="-1" :disabled="item.disabled" :reason="!writable ? readOnlyReason(state) : '当前账号没有修改来源需求的权限。'"><button type="button" role="menuitem" tabindex="-1"
          :disabled="item.disabled" :class="{ 'pm-task-more-separated': item.separated }" @click="select(item)">{{ item.label }}</button></ProcurementDisabledHint>
      </section>
    </Teleport>
  </div>
  <ProcurementDisabledHint v-if="primary" :disabled="!writable || suspended" :reason="(!writable) ? (readOnlyReason(state)) : (suspended) ? ('请先完成并关闭当前弹窗，再办理此操作。') : ''"><button ref="primaryButton" type="button" class="pm-button pm-primary" :disabled="!writable || suspended"
    @click="emit('action', primary.kind, { taskId: task.id })">{{ primary.label }}</button></ProcurementDisabledHint>
</template>

<style scoped src="./filter-popover.css"></style>
<style scoped>
.pm-task-more { display: inline-flex; }
.pm-task-more-panel { padding: 6px; font-size: 13px; }
.pm-task-more-panel button { display: block; width: 100%; min-height: 36px; padding: 7px 10px; border: 0; border-radius: 5px; background: transparent; color: var(--mj-body); font: inherit; text-align: left; cursor: pointer; }
.pm-task-more-panel button:hover:enabled, .pm-task-more-panel button:focus-visible { background: var(--mj-workspace); outline: none; }
.pm-task-more-panel button:disabled { opacity: .55; cursor: not-allowed; }
.pm-task-more-panel .pm-task-more-separated { margin-top: 6px; border-top: 1px solid var(--mj-border); border-radius: 0; }
</style>
