<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Check, X } from '@lucide/vue';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
const props = defineProps({
  directorySearch: Boolean, compact: Boolean,
  placeholder: { type: String, default: '输入姓名搜索，可多选' },
  unit: { type: String, default: '人' }, loadingText: { type: String, default: '正在加载人员…' },
  emptyText: { type: String, default: '没有匹配的人员，请更换关键词。' }, required: { type: Boolean, default: true },
  modelValue: { type: Array, default: () => [] }, options: { type: Array, default: () => [] },
  inputId: String, ariaLabel: { type: String, default: '负责人' }, disabled: Boolean, invalid: Boolean,
  describedBy: String, visibleValues: Array, loading: Boolean, remote: Boolean, menuZIndex: { type: Number, default: 1300 },
});
const emit = defineEmits(['update:modelValue', 'search']);
const root = ref(null), input = ref(null), menu = ref(null), open = ref(false), query = ref(''), active = ref(0), position = ref({});
const uid = useId(), listId = `${uid}-people`;
let blurTimer;
const selected = computed(() => props.modelValue.map(value => props.options.find(p => p.value === value) || { value, label: value }));
const matches = computed(() => props.options.filter(p => (!props.visibleValues || props.visibleValues.includes(p.value)) && (props.remote || (props.directorySearch ? matchesDirectorySearchKeyword(query.value, { names: p.label, ids: p.value, pinyin: p.pinyin, pinyinInitials: p.pinyinInitials }) : `${p.label} ${p.description || ''} ${p.searchText || ''}`.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))));
const summary = computed(() => selected.value.map(p => p.label).join('、'));

const activeId = computed(() => open.value && matches.value[active.value] ? `${uid}-${active.value}` : undefined);
const blocked = () => props.disabled || input.value?.matches(':disabled') || root.value?.closest('[inert]');
function place() {
  if (!open.value || !root.value) return;
  if (blocked()) { close(); return; }
  const rect = root.value.getBoundingClientRect();
  const below = innerHeight - rect.bottom - 12, above = rect.top - 12;
  const preferAbove = !!root.value.closest('[data-people-menu-above]');
  const up = preferAbove || below < 160 && above > below;
  const minimumHeight = preferAbove ? 40 : 100;
  const width = Math.min(rect.width, innerWidth - 24);
  position.value = { left: `${Math.max(12, Math.min(rect.left, innerWidth - width - 12))}px`, width: `${width}px`,
    maxHeight: `${Math.max(minimumHeight, Math.min(260, (up ? above : below) - 6))}px`, zIndex: props.menuZIndex,
    ...(up ? { bottom: `${innerHeight - rect.top + 6}px` } : { top: `${rect.bottom + 6}px` }) };
}
function show() { if (blocked()) return; if (!open.value) { open.value = true; query.value = ''; active.value = 0; emit('search', ''); } nextTick(place); }
function focusSearch(value = query.value, request = true) {
  if (blocked()) return;
  open.value = true; query.value = value; active.value = 0;
  input.value?.focus();
  if (request) emit('search', value);
  nextTick(place);
}
defineExpose({ focusSearch });
function close() { open.value = false; query.value = ''; }
function search(event) { query.value = event.target.value; active.value = 0; if (!open.value) open.value = true; emit('search', query.value); nextTick(place); }
function update(values) { if (blocked()) return; emit('update:modelValue', values); nextTick(() => { input.value?.focus(); place(); }); }
function toggle(value) {
  if (blocked()) return;
  const selected = props.modelValue.includes(value);
  update(selected ? props.modelValue.filter(v => v !== value) : [...props.modelValue, value]);
  if (!selected && query.value) {
    query.value = ''; active.value = 0;
    emit('search', '');
  }
}
function remove(value) { update(props.modelValue.filter(v => v !== value)); }
function keyboard(event) {
  if (event.isComposing || event.keyCode === 229 || blocked()) return;
  if (event.key === 'Escape' && open.value) { event.preventDefault(); event.stopPropagation(); close(); return; }
  if (event.target !== input.value) return;
  if (event.key === 'Tab') { close(); return; }
  if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
    event.preventDefault();
    if (!open.value) { show(); return; }
    active.value = event.key === 'Home' ? 0 : event.key === 'End' ? Math.max(0, matches.value.length - 1) : Math.max(0, Math.min(matches.value.length - 1, active.value + (event.key === 'ArrowDown' ? 1 : -1)));
    nextTick(() => document.getElementById(activeId.value)?.scrollIntoView({ block: 'nearest' }));
  } else if ((event.key === 'Enter' || event.key === ' ' && !query.value) && open.value) {
    event.preventDefault(); if (matches.value[active.value]) toggle(matches.value[active.value].value);
  } else if (event.key === 'Backspace' && !query.value && props.modelValue.length) remove(props.modelValue.at(-1));
}
function outside(event) { if (!root.value?.contains(event.target) && !menu.value?.contains(event.target)) close(); }
function blur() { clearTimeout(blurTimer); blurTimer = setTimeout(() => { if (!root.value?.contains(document.activeElement)) close(); }, 0); }
watch(() => props.disabled, value => { if (value) close(); });
watch(matches, () => { active.value = Math.min(active.value, Math.max(0, matches.value.length - 1)); });
onMounted(() => { document.addEventListener('pointerdown', outside, true); window.addEventListener('resize', place); window.addEventListener('scroll', place, true); });
onBeforeUnmount(() => { clearTimeout(blurTimer); document.removeEventListener('pointerdown', outside, true); window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true); });
</script>
<template>
  <div ref="root" class="people-picker" :class="{ invalid, disabled, compact }" @focusout="blur" @keydown="keyboard">
    <div class="people-picker-field" @click="input?.focus()">
      <span v-for="person in compact ? [] : selected" :key="person.value" class="people-picker-chip"><span :title="person.label">{{ person.label }}</span><button type="button" :disabled="disabled" :aria-label="`移除${person.label}`" @click.stop="remove(person.value)"><X :size="12"/></button></span>
      <input :id="inputId" ref="input" :value="compact && !open ? summary : query" :title="compact ? summary : undefined" :disabled="disabled" :aria-label="ariaLabel" :aria-describedby="describedBy" :aria-invalid="invalid || undefined" :aria-required="required || undefined" type="text" autocomplete="off" role="combobox" aria-autocomplete="list" aria-haspopup="listbox" :aria-expanded="open" :aria-controls="listId" :aria-activedescendant="activeId" :placeholder="placeholder" @focus="show" @click="show" @input="search"/>
      <button v-if="compact && selected.length" type="button" class="people-picker-clear" :disabled="disabled" :aria-label="`清空${ariaLabel}`" @click.stop="update([])"><X :size="12"/></button>
    </div>
    <div v-if="!compact" class="people-picker-hint"><span aria-live="polite">已选 {{ selected.length }} {{ unit }}</span><button v-if="selected.length" type="button" class="people-picker-clear" :disabled="disabled" :aria-label="`清空${ariaLabel}`" @click.stop="update([])">清空</button></div>
    <slot name="status"/>
    <Teleport to="body"><div v-if="open && !disabled" :id="listId" ref="menu" class="people-picker-menu" :style="position" role="listbox" aria-multiselectable="true" :aria-label="`${ariaLabel}选项`" @mousedown.prevent>
      <button v-for="(person, index) in matches" :id="`${uid}-${index}`" :key="person.value" type="button" tabindex="-1" role="option" :aria-selected="modelValue.includes(person.value)" :class="{ active: active === index }" @mouseenter="active = index" @click="toggle(person.value)"><span class="people-picker-check"><Check v-if="modelValue.includes(person.value)" :size="13"/></span><span class="people-picker-name">{{ person.label }}<small v-if="person.description">{{ person.description }}</small></span></button>
      <p v-if="loading" role="status">{{ loadingText }}</p><p v-else-if="!matches.length" role="status">{{ emptyText }}</p>
    </div></Teleport>
  </div>
</template>
<style scoped>
.people-picker { min-width:0; width:100%; color:var(--mj-field-text,#334155); font-size:14px; }
.people-picker-field { display:flex; align-items:center; flex-wrap:wrap; gap:5px; min-height:var(--mj-field-height,36px); padding:4px 7px; border:1px solid var(--mj-field-border,#cfd8e3); border-radius:var(--mj-field-radius,7px); background:white; }
.people-picker-field:focus-within { border-color:var(--mj-field-focus-border,#60a5fa); box-shadow:var(--mj-field-focus-shadow,0 0 0 3px rgb(96 165 250 / 13%)); }
.people-picker.invalid .people-picker-field { border-color:#ef4444; }
.people-picker.disabled .people-picker-field { background:#f8fafc; }
.people-picker .people-picker-field input { min-height:26px; flex:1; min-width:140px; width:100%; height:26px; padding:0 2px; border:0!important; outline:0!important; box-shadow:none!important; background:transparent; color:inherit; font:inherit; }
.people-picker-field input::placeholder { color:#94a3b8; }
.people-picker-chip { display:inline-flex; align-items:center; max-width:100%; gap:4px; background:#eff6ff; border:1px solid #dbeafe; border-radius:4px; color:#1d4ed8; padding:2px 5px; font-size:12px; }
.people-picker-chip>span { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; max-width:200px; }
.people-picker button { cursor:pointer; }
.people-picker-chip button,.people-picker-clear { display:inline-flex; align-items:center; justify-content:center; border:0; background:transparent; color:inherit; padding:3px; }
.people-picker-hint { display:flex; align-items:center; justify-content:space-between; color:#64748b; font-size:12px; margin-top:4px; }
.people-picker-menu { position:fixed; overflow:auto; padding:5px; background:#fff; border:1px solid #cfd8e3; border-radius:7px; box-shadow:0 12px 30px rgb(15 23 42 / 14%); }
.people-picker-menu button { display:flex; width:100%; align-items:center; gap:9px; padding:8px; border:0; border-radius:4px; background:transparent; text-align:left; color:#334155; font-size:13px; cursor:pointer; }
.people-picker-menu button.active,.people-picker-menu button:hover { background:#eff6ff; }
.people-picker-check { display:flex; align-items:center; justify-content:center; width:16px; height:16px; flex:none; border:1px solid #cbd5e1; border-radius:3px; color:#2563eb; }
[aria-selected="true"]>.people-picker-check { border-color:#60a5fa; background:#dbeafe; }
.people-picker-name { min-width:0; overflow-wrap:anywhere; }
.people-picker-name small { display:block; color:#64748b; font-size:12px; }
.people-picker-menu p { margin:12px; color:#64748b; font-size:13px; }
.people-picker .people-picker-chip button { width:20px; height:20px; min-height:20px; padding:0; flex:none; }
.people-picker .people-picker-clear { color:#2563eb; font:inherit; padding:0; height:20px; min-height:20px; }
.people-picker button:focus-visible { outline:2px solid #60a5fa; outline-offset:2px; }
.people-picker button:disabled { cursor:not-allowed; opacity:.5; }
.people-picker.compact .people-picker-field { flex-wrap:nowrap; height:var(--mj-field-height,32px); min-height:30px; padding:0 7px; }
.people-picker.compact .people-picker-field input { min-width:0; width:0; text-overflow:ellipsis; }
.people-picker.compact .people-picker-clear { flex:none; }
</style>
