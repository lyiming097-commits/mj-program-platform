<script setup lang="ts">
import { ArrowDown, ArrowUp, X } from '@lucide/vue'
import PersonnelPicker from './PersonnelPicker.vue'
import type { AuthUser } from './types'
const props = defineProps<{ modelValue: string[]; users: AuthUser[]; roleLabel: string; sequential?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [string[]] }>()
function person(id: string) { return props.users.find(user => user.username === id) }
function toggle(id: string) { emit('update:modelValue', props.modelValue.filter(value => value !== id)) }
function move(index: number, delta: number) {
  const next = [...props.modelValue], destination = index + delta
  if (destination < 0 || destination >= next.length) return
  ;[next[index], next[destination]] = [next[destination]!, next[index]!]
  emit('update:modelValue', next)
}
</script>
<template>
  <section class="workflow-assignee-picker" :aria-label="`选择${roleLabel}`">
    <PersonnelPicker :model-value="modelValue" :users="users" label="搜索人员" :menu-label="`${roleLabel}选择`" show-label :show-selection="false" :clearable="false" @update:model-value="emit('update:modelValue', $event)" />
    <div class="assignee-selection">
    <div class="assignee-selection-heading"><strong>已选{{ roleLabel }} <span class="assignee-selection-count">{{ modelValue.length }}</span></strong><span v-if="sequential">按列表顺序处理</span></div>
    <ol v-if="modelValue.length" class="assignee-selected" :aria-label="`已选${roleLabel}`">
      <li v-for="(id, index) in modelValue" :key="id">
        <span class="sequential-assignee-order">{{ index + 1 }}</span>
        <span class="assignee-person"><strong>{{ person(id)?.displayName || id }}</strong><small>{{ person(id)?.department || (person(id) ? '未分配部门' : '已不可用，请重新选择') }}</small></span>
        <div class="assignee-order-actions">
          <template v-if="sequential">
            <button type="button" class="icon-button small-icon" :disabled="index === 0" :aria-label="`上移${roleLabel} ${index + 1}`" @click="move(index, -1)"><ArrowUp :size="14" /></button>
            <button type="button" class="icon-button small-icon" :disabled="index === modelValue.length - 1" :aria-label="`下移${roleLabel} ${index + 1}`" @click="move(index, 1)"><ArrowDown :size="14" /></button>
          </template>
          <button type="button" class="icon-button small-icon" :aria-label="`移除${roleLabel} ${index + 1}`" @click="toggle(id)"><X :size="14" /></button>
        </div>
      </li>
    </ol>
    <p v-else class="assignee-selection-empty">请从上方选择{{ roleLabel }}</p>
    </div>
  </section>
</template>
<style scoped>
.workflow-assignee-picker { --assignee-picker-gap: 8px; --assignee-picker-radius: 8px; --assignee-picker-hover: var(--mj-color-primary-soft, #eff6ff); --assignee-picker-surface: var(--mj-color-surface, #fff); --assignee-picker-control-height: 36px; }
.workflow-assignee-picker { display: grid; gap: var(--assignee-picker-gap); margin-bottom: 18px; }
.assignee-person { display: grid; gap: 4px; min-width: 0; overflow-wrap: anywhere; }
.assignee-person strong, .assignee-selection-heading strong { font-size: 12px; font-weight: 500; }
.assignee-person small, .assignee-selection-heading > span { font-size: 12px; color: var(--muted); }
.assignee-selection { border: 1px solid var(--line); border-radius: var(--assignee-picker-radius); overflow: hidden; margin-top: 4px; }
.assignee-selection-heading { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 4px; padding: var(--assignee-picker-gap); background: var(--mj-color-surface-muted, #f8fafc); }
.assignee-selection-heading strong { display: flex; align-items: center; gap: 6px; }
.assignee-selection-count { display: inline-grid; place-items: center; min-width: 20px; height: 20px; padding: 0 5px; border-radius: 4px; background: var(--assignee-picker-hover); color: var(--blue); font-variant-numeric: tabular-nums; }
.assignee-selected { display: grid; padding: 0; margin: 0; list-style: none; }
.assignee-selected li { display: flex; align-items: center; gap: var(--assignee-picker-gap); padding: var(--assignee-picker-gap); border-top: 1px solid var(--line); }
.assignee-selection-empty { margin: 0; padding: var(--assignee-picker-gap); font-size: 12px; color: var(--muted); line-height: 1.6; border-top: 1px solid var(--line); }
.assignee-person { flex: 1; }
.assignee-order-actions { display: flex; flex: none; }
@media (max-width: 960px) { .workflow-assignee-picker { display: none; } }
</style>
