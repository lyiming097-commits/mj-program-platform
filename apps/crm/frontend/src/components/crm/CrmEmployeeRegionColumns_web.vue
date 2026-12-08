<script setup>
import { computed, nextTick, reactive, watch } from 'vue';
import { ChevronRight, Search } from '@lucide/vue';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
import { changeTerritory, territoryStates } from './sales-territories.js';

const props = defineProps({
  directory: { type: Object, required: true },
  person: { type: Object, default: null },
  codes: { type: Array, required: true },
  editable: Boolean,
  busy: Boolean,
  error: { type: String, default: '' },
});
const emit = defineEmits(['change', 'reload']);

const active = reactive({ province: '', city: '', district: '' });
const search = reactive({ province: '', city: '', district: '' });
const options = {};
const states = computed(() => territoryStates(props.codes, props.directory));
const province = computed(() => props.directory.byCode.get(active.province));
const city = computed(() => props.directory.byCode.get(active.city));
const disabled = computed(() => !props.editable || props.busy || !props.person);
const regions = code => props.directory.children.get(code) || [];
const stateFor = code => states.value.get(code) || 'empty';

const columns = computed(() => [
  { key: 'province', label: '省份', title: '省份', rows: regions(''), empty: '暂无省份' },
  { key: 'city', label: '城市', title: province.value ? `${province.value.name} · 城市` : '城市',
    rows: active.province ? regions(active.province) : [], empty: province.value ? '暂无城市' : '请先选择省份' },
  { key: 'district', label: '区县', title: city.value ? `${city.value.name} · 区县` : '区县',
    rows: active.city ? regions(active.city) : [], empty: city.value ? '暂无区县' : '请先选择城市' },
].map(column => ({
  ...column,
  allChecked: column.rows.length > 0 && column.rows.every(row => stateFor(row.code) === 'full'),
  anyChecked: column.rows.some(row => stateFor(row.code) !== 'empty'),
  visibleRows: column.rows.filter(row => matchesDirectorySearchKeyword(search[column.key], {
    names: row.name, ids: row.code, pinyin: row.pinyin, pinyinInitials: row.pinyinInitials,
  })),
})));

function openRegion(level, code) {
  active[level] = code;
  if (level === 'province') {
    const cities = regions(code);
    active.city = (cities.find(row => stateFor(row.code) !== 'empty') || cities[0])?.code || '';
    search.city = '';
    if (options.city) options.city.scrollTop = 0;
  }
  if (level !== 'district') {
    active.district = '';
    search.district = '';
    if (options.district) options.district.scrollTop = 0;
  }
}

function selectRegion(row, checked) {
  if (disabled.value) return;
  emit('change', changeTerritory(props.codes, row.code, checked, props.directory));
  openRegion(row.level, row.code);
}

function selectAll(column, checked) {
  if (disabled.value || !column.rows.length) return;
  if (column.key === 'province') {
    emit('change', column.rows.reduce((codes, row) => changeTerritory(codes, row.code, checked, props.directory), props.codes));
  } else {
    const parentCode = column.key === 'city' ? active.province : active.city;
    emit('change', changeTerritory(props.codes, parentCode, checked, props.directory));
  }
}

function revealActive(level) {
  const container = options[level];
  const row = container?.querySelector('.selected');
  if (!row) return;
  const offset = row.offsetTop - container.scrollTop;
  if (offset < 0) container.scrollTop = row.offsetTop;
  if (offset + row.offsetHeight > container.clientHeight) {
    container.scrollTop = row.offsetTop + row.offsetHeight - container.clientHeight;
  }
}

watch([() => props.person?.userId, () => props.directory], async () => {
  search.province = '';
  const provinces = props.person ? regions('') : [];
  openRegion('province', (provinces.find(row => stateFor(row.code) !== 'empty') || provinces[0])?.code || '');
  await nextTick();
  revealActive('province');
  revealActive('city');
}, { immediate: true });
</script>

<template>
  <section class="employee-regions" aria-label="人员负责区域">
    <h3 class="employee-regions-title">{{ person ? `${person.name}的负责区域` : '负责区域' }}</h3>
    <div v-if="error" class="employee-regions-alert" role="alert">
      {{ error }} <button type="button" @click="emit('reload')">重新加载</button>
    </div>
    <div class="employee-region-columns">
      <section v-for="column in columns" :key="column.key" class="employee-region-column" :aria-label="column.title">
        <header class="employee-region-heading">
          <h4>{{ column.title }}</h4>
          <label class="employee-region-search">
            <Search :size="13" aria-hidden="true" />
            <input v-model="search[column.key]" :aria-label="`搜索${column.label}`" placeholder="搜索名称、代码或拼音" :disabled="busy" />
          </label>
        </header>
        <label class="employee-region-row employee-region-all" :title="search[column.key] ? '全选包含本列搜索隐藏的区域' : undefined">
          <input type="checkbox" :aria-label="`全选${column.label}`" :checked="column.allChecked"
            :indeterminate="column.anyChecked && !column.allChecked" :disabled="disabled || !column.rows.length"
            @change="selectAll(column, $event.target.checked)" />
          <span>全选</span>
        </label>
        <div :ref="element => options[column.key] = element" class="employee-region-options">
          <div v-for="row in column.visibleRows" :key="row.code" class="employee-region-row" :class="{ selected: active[column.key] === row.code }">
            <input type="checkbox" :aria-label="`负责${row.path}`" :checked="stateFor(row.code) === 'full'"
              :indeterminate="stateFor(row.code) === 'partial'" :disabled="disabled"
              @change="selectRegion(row, $event.target.checked)" />
            <button type="button" :aria-label="`查看${row.path}`" :aria-pressed="active[column.key] === row.code"
              :disabled="busy" @click="openRegion(column.key, row.code)">
              <span>{{ row.name }}</span><ChevronRight v-if="column.key !== 'district'" :size="14" aria-hidden="true" />
            </button>
          </div>
          <p v-if="!column.visibleRows.length" class="employee-region-empty">{{ search[column.key] ? '无匹配区域' : column.empty }}</p>
        </div>
      </section>
    </div>
  </section>
</template>

<style scoped>
.employee-regions { display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }
.employee-regions-title { display: flex; align-items: center; flex-shrink: 0; min-height: 36px; padding: 6px 10px; border-bottom: 1px solid var(--mj-border, #dbe4ef); font-size: 14px; font-weight: 600; overflow-wrap: anywhere; }
.employee-region-columns { flex: 1; min-height: 0; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); }
.employee-region-column { display: flex; flex-direction: column; min-width: 0; min-height: 0; border-inline-end: 1px solid var(--mj-border, #dbe4ef); }
.employee-region-column:last-child { border-inline-end: 0; }
.employee-region-heading { display: flex; flex-direction: column; gap: 8px; padding: 10px; background: var(--mj-surface-muted, #f6f8fb); border-bottom: 1px solid var(--mj-border, #dbe4ef); }
h4 { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; font-size: 13px; }
.employee-region-search { display: flex; align-items: center; gap: 6px; min-width: 0; color: #94a3b8; height: 30px; padding: 0 8px; border: 1px solid var(--mj-border, #dbe4ef); border-radius: 4px; background: var(--mj-surface, #fff); }
.employee-region-search svg { flex-shrink: 0; }
.employee-region-search:focus-within { border-color: var(--mj-primary, #2563eb); }
.employee-region-search input { min-width: 0; width: 100%; height: 100%; color: var(--mj-text, #0f172a); outline: none; font-size: 12px; background: transparent; }
.employee-region-options { position: relative; flex: 1; min-height: 0; overflow: auto; scrollbar-width: thin; }
.employee-region-row { display: flex; align-items: center; gap: 8px; min-height: 37px; padding: 0 10px; border-bottom: 1px solid var(--mj-table-border, #e5edf6); font-size: 13px; }
.employee-region-row:hover { background: var(--mj-surface-muted, #f8fafc); }
.employee-region-row.selected { background: var(--mj-primary-soft, #eff6ff); }
.employee-region-row input { width: 14px; height: 14px; flex-shrink: 0; accent-color: var(--mj-primary, #2563eb); }
.employee-region-row input:disabled { opacity: .65; }
.employee-region-row button { display: flex; align-items: center; justify-content: space-between; flex: 1; gap: 4px; min-width: 0; min-height: 36px; text-align: left; }
.employee-region-row button span { overflow-wrap: anywhere; }
.employee-region-row button svg { flex-shrink: 0; }
.employee-region-row :is(button, input):focus-visible { outline: 2px solid var(--mj-primary, #2563eb); outline-offset: 1px; }
.employee-region-all { flex-shrink: 0; color: #334155; font-size: 15px; }
.employee-region-empty { padding: 14px 8px; color: var(--mj-muted, #64748b); }
.employee-regions-alert { padding: 8px 10px; color: #b91c1c; background: #fef2f2; }
.employee-regions-alert button { text-decoration: underline; }
</style>
