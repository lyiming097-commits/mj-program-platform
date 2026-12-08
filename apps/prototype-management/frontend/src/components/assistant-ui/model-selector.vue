<script setup>
import { computed, ref, watch } from 'vue';
import { Check, ChevronDown } from '@lucide/vue';
import {
  PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger,
  RadioGroupIndicator, RadioGroupItem, RadioGroupRoot,
} from 'reka-ui';

const props = defineProps({
  options: { type: Object, required: true },
  choice: Object,
  scope: String,
  disabled: Boolean,
});
const emit = defineEmits(['change']);
const open = ref(false), search = ref('');
const effortLabels = { none: '无', minimal: '极低', low: '低', medium: '中', high: '高', xhigh: '极高', max: '最高', ultra: '超高' };
const effortName = value => effortLabels[value] || value;
const selectedId = computed(() => props.choice?.model_id || '');
const model = computed(() => props.options.models.find(row => row.id === (selectedId.value || props.options.default_model_id)));
const selectedName = computed(() => model.value?.name || (selectedId.value ? `${selectedId.value}（不可用）` : '默认模型'));
const effort = computed(() => props.choice?.reasoning_effort ?? model.value?.default_reasoning_effort ?? '');
const triggerLabel = computed(() => {
  const name = !selectedId.value && model.value ? `默认模型（${selectedName.value}）` : selectedName.value;
  return `选择模型，当前为${name}${effort.value ? `，思考深度${effortName(effort.value)}` : ''}`;
});
const searchable = computed(() => props.options.models.length > 5);
const filtered = computed(() => {
  const query = search.value.trim().toLocaleLowerCase();
  return query ? props.options.models.filter(row =>
    `${row.name} ${row.id} ${row.description}`.toLocaleLowerCase().includes(query)) : props.options.models;
});

function selectModel(id) {
  if (!props.disabled) emit('change', id || null);
}
function setEffort(value) {
  if (!props.disabled && model.value?.reasoning_efforts.includes(value)) emit('change', model.value.id, value);
}
function dismiss() {
  if (!open.value) return false;
  open.value = false;
  return true;
}
watch(open, value => { if (!value) search.value = ''; });
watch([() => props.scope, () => props.disabled], dismiss);
defineExpose({ dismiss });
</script>

<template>
  <PopoverRoot v-model:open="open">
    <PopoverTrigger type="button" class="edit-model-trigger" :disabled="disabled"
      :data-composer-popup="open ? '' : undefined" :aria-label="triggerLabel">
      <span class="edit-model-name">{{ selectedName }}</span>
      <span v-if="effort" class="edit-model-effort">{{ effortName(effort) }}</span>
      <ChevronDown :size="14" aria-hidden="true" />
    </PopoverTrigger>
    <PopoverPortal>
      <PopoverContent side="top" align="start" :side-offset="6" :collision-padding="8" hide-when-detached
        class="assistant-ui-surface edit-model-popup" data-composer-popup
        @escape-key-down="dismiss">
        <input v-if="searchable" v-model="search" type="search" class="edit-model-search"
          aria-label="搜索模型" placeholder="搜索模型" @keydown.enter.stop />
        <RadioGroupRoot :model-value="selectedId" class="edit-model-options" aria-label="模型"
          @update:model-value="selectModel">
          <RadioGroupItem v-if="!search.trim()" value="" type="button" class="edit-model-option"
            @click="selectedId === '' && selectModel('')">
            <span>默认模型</span>
            <RadioGroupIndicator class="edit-model-check"><Check :size="15" aria-hidden="true" /></RadioGroupIndicator>
          </RadioGroupItem>
          <RadioGroupItem v-for="row in filtered" :key="row.id" :value="row.id" type="button"
            class="edit-model-option" @click="selectedId === row.id && effort && !row.reasoning_efforts.includes(effort) && selectModel(row.id)">
            <span class="edit-model-copy"><span>{{ row.name }}</span><small v-if="row.description">{{ row.description }}</small></span>
            <RadioGroupIndicator class="edit-model-check"><Check :size="15" aria-hidden="true" /></RadioGroupIndicator>
          </RadioGroupItem>
        </RadioGroupRoot>
        <p v-if="!filtered.length" class="edit-model-empty" role="status">没有匹配的模型。</p>
        <div v-if="model?.reasoning_efforts.length" class="edit-model-reasoning">
          <span>思考深度</span>
          <RadioGroupRoot :model-value="effort" orientation="horizontal" class="edit-model-levels" aria-label="思考深度"
            @update:model-value="setEffort">
            <RadioGroupItem v-for="level in model.reasoning_efforts" :key="level" :value="level"
              type="button" class="edit-model-level">{{ effortName(level) }}</RadioGroupItem>
          </RadioGroupRoot>
        </div>
      </PopoverContent>
    </PopoverPortal>
  </PopoverRoot>
</template>

<style scoped>
.edit-model-trigger { display: inline-flex; align-items: center; gap: 5px; min-width: 0; max-width: 100%; padding: 3px 7px; border-radius: 999px; color: var(--mj-muted, #64748b); font-size: 12px; line-height: 20px; }
.edit-model-trigger:is(:hover, [data-state="open"]), .edit-model-option:is(:hover, :focus-visible) { background: var(--mj-workspace, #f1f5f9); color: var(--mj-text, #0f172a); }
.edit-model-trigger:disabled { opacity: .5; }
.edit-model-trigger svg, .edit-model-effort, .edit-model-check { flex: none; }
.edit-model-name { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.edit-model-effort { color: var(--mj-muted, #64748b); }
:global(.edit-model-popup) { z-index: var(--mj-layer-dialog-menu, 180); width: min(280px, var(--reka-popover-content-available-width, 280px)); max-height: var(--reka-popover-content-available-height); overflow: auto; border: 1px solid var(--mj-border, #e2e8f0); border-radius: 12px; padding: 6px; background: var(--mj-surface, #fff); color: var(--mj-text, #0f172a); box-shadow: 0 8px 24px rgb(15 23 42 / .14); font-size: 13px; }
.edit-model-search { width: 100%; margin-bottom: 4px; padding: 6px 8px; border-bottom: 1px solid var(--mj-border, #e2e8f0); }
.edit-model-option { display: flex; width: 100%; align-items: center; justify-content: space-between; gap: 8px; padding: 6px 8px; border-radius: 7px; text-align: left; }
.edit-model-copy { display: grid; min-width: 0; overflow-wrap: anywhere; }
.edit-model-copy small, .edit-model-empty { color: var(--mj-muted, #64748b); }
.edit-model-check, .edit-model-level[data-state="checked"] { color: var(--mj-primary, #2563eb); }
.edit-model-empty { padding: 6px 8px; }
.edit-model-reasoning { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 4px 8px; padding: 6px 4px 1px; border-top: 1px solid var(--mj-border, #e2e8f0); }
.edit-model-levels { display: flex; flex-wrap: wrap; gap: 2px; }
.edit-model-level { padding: 3px 6px; border-radius: 6px; }
.edit-model-level[data-state="checked"] { background: var(--mj-primary-soft, #eff6ff); }
@media (forced-colors: active) {
  .edit-model-level[data-state="checked"] { outline: 1px solid Highlight; }
}
</style>
