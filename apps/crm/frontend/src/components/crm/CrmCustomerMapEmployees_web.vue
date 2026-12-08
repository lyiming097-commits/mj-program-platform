<script setup>
import { computed, nextTick, ref, useId, watch } from 'vue';
import { X } from '@lucide/vue';
import { matchesEmployeeSearch } from './employee-search.js';

const props = defineProps({
  people: { type: Array, required: true },
  area: { type: String, default: '' },
  loading: Boolean,
  error: { type: String, default: '' },
});
const emit = defineEmits(['open-search', 'retry']);
const selected = defineModel({ type: String, default: '' });
const input = ref(null);
const query = ref('');
const open = ref(false);
const cursor = ref(0);
const id = useId();
const activeOption = computed(() => props.people.find(person => person.userId === selected.value));
const options = computed(() => [{ userId: '', name: '全部' }, ...(props.area ? props.people : activeOption.value ? [activeOption.value] : [])]);
const results = computed(() => query.value.trim() ? props.people.filter(row => matchesEmployeeSearch(query.value, row)) : []);
const expanded = computed(() => open.value && Boolean(query.value.trim()));
const department = person => person.departments?.map(row => row.name).join('、') || '';

function select(person, fromSearch = false) {
  selected.value = person.userId;
  query.value = fromSearch ? person.name : '';
  if (fromSearch) input.value?.focus({ preventScroll: true });
  open.value = false;
}

function openSearch() {
  emit('open-search');
  open.value = true;
}

function navigate(event) {
  if (event.key === 'Escape' && expanded.value) {
    event.preventDefault();
    event.stopPropagation();
    open.value = false;
  } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    if (!results.value.length) return;
    event.preventDefault();
    const count = results.value.length;
    const position = event.key === 'ArrowDown' ? 1 : -1;
    cursor.value = open.value ? (cursor.value + position + count) % count : position > 0 ? 0 : count - 1;
    openSearch();
    nextTick(() => document.getElementById(`${id}-${cursor.value}`)?.scrollIntoView({ block: 'nearest' }));
  } else if (event.key === 'Enter' && expanded.value && results.value[cursor.value]) {
    event.preventDefault();
    select(results.value[cursor.value], true);
  }
}

watch(query, () => { cursor.value = 0; });
watch(results, () => { cursor.value = Math.min(cursor.value, Math.max(0, results.value.length - 1)); });
watch(() => props.area, () => { query.value = ''; open.value = false; });
</script>

<template>
  <div class="crm-map-employee-filter" @wheel.stop @mousedown.stop
    @focusout="!$event.currentTarget.contains($event.relatedTarget) && (open = false)">
    <div class="crm-map-employee-options" role="group" aria-label="地图业务员筛选" :aria-busy="loading">
      <label v-for="person in options" :key="person.userId" :title="department(person)" class="crm-map-employee-option"
        :class="{ 'is-selected': person.userId === selected }">
        <input type="checkbox" :aria-label="person.userId ? person.name : '全部业务员'" :checked="person.userId === selected"
          @change="$event.currentTarget.checked = true; select(person)" />
        <span>{{ person.name }}</span>
      </label>
    </div>
    <div class="crm-map-employee-search">
      <input ref="input" v-model="query" type="text" role="combobox" aria-label="搜索地图业务员" aria-autocomplete="list" aria-haspopup="listbox"
        :aria-expanded="expanded" :aria-controls="id" :aria-activedescendant="expanded && results.length ? `${id}-${cursor}` : undefined"
        placeholder="姓名 / 拼音" autocomplete="off" @input="openSearch" @focus="openSearch" @keydown="navigate" />
      <button v-if="query" type="button" class="crm-map-employee-clear" aria-label="清除业务员搜索" title="清除业务员搜索"
        @mousedown.prevent @click="select(options[0], true); query = ''"><X :size="13" aria-hidden="true" /></button>
    </div>
    <button v-if="error" type="button" class="text-[11px] text-red-700 underline" :title="error" aria-label="重新读取地图业务员" @click="emit('retry')">重试</button>
    <div v-if="expanded" :id="id" class="crm-map-employee-candidates" role="listbox" aria-label="地图业务员候选">
      <button v-for="(person, position) in results" :id="`${id}-${position}`" :key="person.userId" type="button" role="option" tabindex="-1"
        :aria-selected="selected === person.userId" class="crm-map-employee-candidate" :class="{ 'is-active': position === cursor }"
        :title="[person.name, department(person), person.userId].filter(Boolean).join(' · ')"
        @mouseenter="cursor = position" @mousedown.prevent @click="select(person, true)">
        <span class="max-w-[55%] truncate text-xs">{{ person.name }}</span>
        <small class="min-w-0 flex-1 truncate text-[11px] text-slate-500">{{ department(person) }}</small>
      </button>
      <p v-if="!results.length" class="p-2 text-xs text-slate-500" role="status">{{ loading ? '读取中…' : error ? '人员读取失败' : '无匹配业务员' }}</p>
    </div>
  </div>
</template>

<style scoped>
.crm-map-employee-filter { position:relative; z-index:45; display:flex; flex:none; align-items:center; gap:6px; min-width:0; min-height:36px; padding:4px 8px; border-bottom:1px solid #e2e8f0; background:white; font-size:12px; }
.crm-map-employee-options { display:flex; flex:1 1 0; align-items:center; gap:8px; min-width:48px; overflow:auto hidden; white-space:nowrap; scrollbar-width:thin; overscroll-behavior-x:contain; }
.crm-map-employee-option { display:inline-flex; flex:none; align-items:center; gap:4px; height:26px; color:#475569; cursor:pointer; }
.crm-map-employee-option.is-selected { color:#1d4ed8; font-weight:600; }
.crm-map-employee-option input { appearance:auto; flex:none; width:13px; height:13px; margin:0; accent-color:#2563eb; }
.crm-map-employee-search { position:relative; flex:0 1 112px; min-width:86px; width:112px; }
.crm-map-employee-search input { display:block; width:100%; height:27px; min-width:0; padding:3px 23px 3px 6px; border:1px solid #cbd5e1; border-radius:4px; background:white; color:#0f172a; font-size:12px; }
.crm-map-employee-clear { position:absolute; right:2px; top:3px; display:grid; place-items:center; width:21px; height:21px; color:#64748b; }
.crm-map-employee-candidates { position:absolute; z-index:65; top:100%; right:0; left:0; max-height:240px; overflow:auto; overscroll-behavior:contain; border:1px solid #cbd5e1; border-radius:4px; background:white; box-shadow:0 4px 12px #0f172a1f; }
.crm-map-employee-candidate { display:flex; align-items:center; gap:6px; width:100%; min-height:30px; padding:5px 8px; text-align:left; }
.crm-map-employee-candidate.is-active { background:#eff6ff; color:#1d4ed8; }
.crm-map-employee-filter :is(input,button):focus-visible { outline:2px solid #2563eb; outline-offset:-2px; }
</style>
