<script setup>
import { computed, useId } from 'vue';
import { ArrowRight, Check } from '@lucide/vue';
import { CONFIG_STAGES } from './priceChangeFlow.js';

const props = defineProps({ flow: Object, config: Object, availableStages: Array, editable: Boolean, busy: Boolean, initiatorName: String });
const emit = defineEmits(['change']);
const groupName = useId();
const preparing = computed(() => ['draft', 'rejected', 'withdrawn'].includes(props.flow.status));
const entryIndex = computed(() => Math.max(0, CONFIG_STAGES.findIndex(stage => stage.key === props.flow.entryStage)));
const currentIndex = computed(() => props.flow.status === 'published' ? 3
  : props.flow.status === 'first' ? 1 : ['second', 'ignored'].includes(props.flow.status) ? 2 : entryIndex.value);
const stages = computed(() => CONFIG_STAGES.map((stage, index) => {
  const approval = props.flow.approvals?.find(item => item.stage === stage.key);
  const skipped = index < entryIndex.value || (!props.editable && Boolean(approval?.skipped));
  const done = !skipped && (!preparing.value || props.editable)
    && ((!props.editable && Boolean(approval?.approvedAt)) || index < currentIndex.value);
  const current = props.flow.status !== 'ignored' && !skipped && !done && index === currentIndex.value;
  return { ...stage, index, skipped, done, current,
    selected: props.flow.entryStage === stage.key,
    available: props.availableStages.includes(stage.key),
    person: stage.key === 'initiation' ? props.flow.initiatorName || props.initiatorName || '—'
      : (!props.editable && (approval?.name || approval?.userId)) || props.config.members[stage.key]?.[0]?.name || '未设置',
  };
}));
function choose(stage) {
  if (!props.editable || props.busy || !stage.available) return;
  emit('change', stage.key);
}
</script>

<template>
  <fieldset class="pc-progress" :disabled="busy">
    <legend class="pc-progress-legend">{{ editable ? '发起阶段选择' : '流程进度' }}</legend>
    <div class="pc-progress-layout">
      <span class="pc-progress-label" aria-hidden="true">{{ editable ? '发起阶段选择' : '流程进度' }}</span>
      <ol class="pc-progress-stages" aria-label="审批流程">
      <li v-for="stage in stages" :key="stage.key" :class="{ 'is-current': stage.current, 'is-done': stage.done, 'is-skipped': stage.skipped, 'is-selected': editable && stage.selected }" :aria-current="stage.current ? 'step' : undefined">
        <component :is="editable ? 'label' : 'div'" class="pc-progress-stage" :class="{ 'is-selectable': editable && stage.available && !busy, 'is-unavailable': editable && !stage.available }">
          <input v-if="editable" type="radio" :name="groupName" :aria-label="`从${stage.label}发起`" :checked="stage.selected" :disabled="busy || !stage.available" @change="choose(stage)" />
          <span class="pc-progress-marker" aria-hidden="true"><Check v-if="stage.done" :size="16" /><span v-else>{{ stage.index + 1 }}</span></span>
          <span class="pc-progress-info"><strong>{{ stage.label }}</strong><span>{{ stage.person }}</span></span>
        </component>
        <ArrowRight v-if="stage.index < stages.length - 1" class="pc-progress-arrow" :size="16" aria-hidden="true" />
      </li>
      </ol>
    </div>
  </fieldset>
</template>

<style scoped>
.pc-progress { --progress-marker: 26px; --progress-max-width: 760px; --progress-label-width: 84px; --progress-label-gap: 12px; --progress-gap: 20px; --progress-connector: 16px; width: 100%; max-width: var(--progress-max-width); box-sizing: border-box; margin: 0 0 var(--pc-pad); padding: 12px; border: 1px solid var(--pc-line); border-radius: var(--pc-radius); background: var(--pc-surface); min-width: 0; }
.pc-progress-legend { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.pc-progress-layout { display: grid; grid-template-columns: var(--progress-label-width) minmax(0, 1fr); align-items: center; gap: var(--progress-label-gap); min-width: 0; }
.pc-progress-label { color: var(--pc-text); font-size: 14px; font-weight: 600; white-space: nowrap; }
.pc-progress-stages { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--progress-gap); margin: 0; padding: 0; list-style: none; }
.pc-progress-stages li { position: relative; display: flex; min-width: 0; }
.pc-progress-arrow { position: absolute; top: 50%; right: calc((var(--progress-gap) + var(--progress-connector)) / -2); width: var(--progress-connector); height: var(--progress-connector); transform: translateY(-50%); color: var(--pc-muted); pointer-events: none; }
.is-done .pc-progress-arrow { color: var(--pc-primary); }
.pc-progress-stage { position: relative; display: flex; align-items: center; flex: 1; gap: 10px; min-width: 0; min-height: 64px; padding: 10px 12px; border: 1px solid var(--pc-line); border-radius: var(--pc-radius); background: var(--pc-surface); }
.pc-progress-stage input { position: absolute; inset: 0; z-index: 1; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: inherit; }
.pc-progress-stage:has(input:focus-visible) { outline: 2px solid var(--pc-primary); outline-offset: 4px; }
.pc-progress-marker { display: flex; align-items: center; justify-content: center; width: var(--progress-marker); height: var(--progress-marker); flex-shrink: 0; border: 1px solid #cbd5e1; border-radius: 50%; background: var(--pc-surface); color: var(--pc-muted); font-size: 13px; }
.pc-progress-info { display: flex; flex-direction: column; min-width: 0; gap: 3px; }
.pc-progress-info strong { color: #475569; font-size: 14px; font-weight: 600; white-space: nowrap; }
.pc-progress-info > span { font-size: 12px; color: var(--pc-muted); overflow-wrap: anywhere; }
.is-selectable { cursor: pointer; }
.is-selectable:hover { background: var(--pc-canvas); }
.is-current .pc-progress-stage, .is-selected .pc-progress-stage { border-color: var(--pc-primary); background: var(--pc-primary-soft); }
.is-current .pc-progress-marker, .is-selected .pc-progress-marker { border-color: var(--pc-primary); background: var(--pc-primary); color: white; }
.is-current .pc-progress-info strong, .is-selected .pc-progress-info strong { color: var(--pc-primary); }
.is-done .pc-progress-marker { border-color: var(--pc-primary); background: var(--pc-primary-soft); color: var(--pc-primary); }
.is-skipped .pc-progress-stage { border-color: var(--pc-line); background: var(--pc-canvas); }
.is-skipped .pc-progress-marker { border-color: var(--pc-line); background: var(--pc-line); color: var(--pc-muted); }
.is-skipped .pc-progress-info strong { color: var(--pc-muted); }
.is-unavailable { cursor: default; }
@media (max-width: 1100px) {
  .pc-progress { --progress-label-gap: 10px; --progress-gap: 20px; --progress-connector: 16px; padding: 10px; }
  .pc-progress-stage { gap: 8px; padding: 10px; }
}
</style>
