<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { Check, LoaderCircle, X } from '@lucide/vue';
import { matchesDirectorySearchKeyword } from './directory-search.js';
import { pickerContains } from './picker-dom.js';
import PlatformPickerFrame from './PlatformPickerFrame.vue';

const props = defineProps({
  modelValue: { type: [String, Number, Array], default: '' },
  options: { type: Array, default: () => [] },
  multiple: Boolean, searchable: Boolean, freeValue: Boolean,
  placeholder: { type: String, default: '全部' },
  searchPlaceholder: { type: String, default: '搜索选项' },
  selectedLabel: { type: String, default: '' },
  emptyText: { type: String, default: '暂无匹配选项' },
  loadingText: { type: String, default: '正在加载选项…' },
  ariaLabel: { type: String, default: '表格筛选' },
  inputId: { type: String, default: '' },
  ariaDescribedby: { type: String, default: '' },
  required: Boolean, invalid: Boolean, disabled: Boolean,
  clearable: { type: Boolean, default: true },
  clearButtonLabel: { type: String, default: '' },
  commitOnSelect: { type: Boolean, default: false },
  toggleOnClick: { type: Boolean, default: false },
  fetchOptions: { type: Function, default: null },
  fetchKey: { type: String, default: '' },
  optionDisabled: { type: Function, default: null },
  loading: Boolean,
  error: { type: String, default: '' },
  size: { type: String, default: 'filter' },
  menuWidth: { type: String, default: '' },
  menuWidthClass: { type: String, default: '' },
  alignRight: Boolean,
  menuZIndex: { type: [Number, String], default: '' },
  mode: { type: String, default: 'filter' },
});
const emit = defineEmits(['update:modelValue', 'change', 'retry']);
const uid = useId();
const triggerId = computed(() => props.inputId || `${uid}-trigger`);
const menuId = `${uid}-menu`;
const root = ref(null), trigger = ref(null), menu = ref(null), search = ref(null);
const footer = ref(null);
const setRoot = frame => { root.value = frame?.$el || null; };
const open = ref(false), query = ref(''), active = ref(0), draft = ref([]);
const remote = ref([]), cache = ref(new Map()), fetching = ref(false), fetchError = ref('');
const page = ref(0), hasMore = ref(false), style = ref({});
let request = 0, timer, frame, restoring = false, pointerWasOpen = false, disposed = false;
const normalize = option => {
  const row = option && typeof option === 'object' ? option : { value: option, label: option };
  return { ...row, value: String(row.value ?? row.id ?? ''), label: String(row.label ?? row.name ?? row.value ?? row.id ?? '') };
};
const selected = computed(() => props.multiple ? (Array.isArray(props.modelValue) ? props.modelValue.map(String) : []) : [String(props.modelValue ?? '')]);
const hasValue = computed(() => props.multiple ? selected.value.length > 0 : selected.value[0] !== '');
const inputLabel = computed(() => {
  if (props.multiple) return selected.value.length ? `已选 ${selected.value.length} 项` : '';
  return props.selectedLabel || [...props.options.map(normalize), ...remote.value].find(row => row.value === selected.value[0])?.label || cache.value.get(selected.value[0])?.label || selected.value[0];
});
const rows = computed(() => {
  const values = new Map();
  for (const option of props.options.map(normalize)) {
    if (!query.value || !props.searchable || matchesDirectorySearchKeyword(query.value, { names: option.label, ids: option.value, pinyin: option.pinyin, pinyinInitials: option.pinyinInitials }) || (option.searchText && String(option.searchText).toLowerCase().includes(query.value.toLowerCase()))) values.set(option.value, option);
  }
  for (const row of remote.value) if (!values.has(row.value)) values.set(row.value, row);
  return [...values.values()];
});
const busy = computed(() => fetching.value || props.loading);
const errorText = computed(() => fetchError.value || props.error);
const optionId = index => `${uid}-option-${index}`;
const isDisabled = row => props.disabled || busy.value || row.disabled || Boolean(props.optionDisabled?.(row));
function publish(value) { emit('update:modelValue', value); emit('change', value); }
function position() {
  if (!open.value || !root.value || !trigger.value || !menu.value) return;
  const anchor = root.value.getBoundingClientRect(), view = window.visualViewport;
  const left = (view?.offsetLeft || 0) + 8, top = (view?.offsetTop || 0) + 8;
  const right = left + (view?.width || innerWidth) - 16, bottom = top + (view?.height || innerHeight) - 16;
  const below = Math.max(0, bottom - anchor.bottom - 5), above = Math.max(0, anchor.top - top - 5);
  const upwards = below < 250 && above > below;
  const width = Math.min(props.menuWidth ? parseFloat(props.menuWidth) : anchor.width, right - left);
  style.value = { width: `${width}px`, maxWidth: `${right-left}px`, maxHeight: `${Math.max(80, Math.min(360, upwards ? above : below))}px`,
    left: `${Math.max(left, Math.min(props.alignRight ? anchor.right-width : anchor.left, right-width))}px`,
    top: upwards ? 'auto' : `${anchor.bottom+5}px`, bottom: upwards ? `${innerHeight-anchor.top+5}px` : 'auto',
    zIndex: props.menuZIndex || (trigger.value.closest('[aria-modal="true"]') ? 'var(--mj-layer-dialog-menu, 180)' : 'var(--mj-layer-menu, 90)') };
}
function schedulePosition(event) {
  if (event?.target instanceof Node && menu.value?.contains(event.target)) return;
  cancelAnimationFrame(frame); frame = requestAnimationFrame(position);
}
async function load(nextPage = 1) {
  if (!props.fetchOptions || props.disabled) return;
  const ticket = ++request, scope = props.fetchKey, keyword = query.value;
  fetching.value = true; fetchError.value = '';
  if (nextPage === 1) remote.value = [];
  try {
    const result = await props.fetchOptions({ q: keyword, query: keyword, page: nextPage, pageSize: 50 });
    if (disposed || ticket !== request || scope !== props.fetchKey || !open.value) return;
    const data = Array.isArray(result) ? { items: result } : result;
    if (!data || !Array.isArray(data.items)) throw new Error('候选数据格式错误');
    const values = new Map((nextPage === 1 ? [] : remote.value).map(row => [row.value, row]));
    for (const value of data.items) { const row = normalize(value); values.set(row.value, row); cache.value.set(row.value, row); }
    remote.value = [...values.values()]; page.value = nextPage;
    const total = data.total ?? data.pagination?.total;
    hasMore.value = data.hasMore ?? (total != null ? nextPage * 50 < Number(total) : data.items.length === 50);
  } catch (error) {
    if (!disposed && ticket === request) fetchError.value = error.message || '加载失败，请重试';
  } finally { if (ticket === request) { fetching.value = false; nextTick(position); } }
}
async function openMenu() {
  if (props.disabled || restoring || open.value) return;
  draft.value = props.multiple ? [...selected.value] : [];
  query.value = ''; active.value = 0; open.value = true;
  await nextTick(); position();
  if (props.multiple && props.searchable) search.value?.focus();
  if (props.fetchOptions) void load();
}
async function closeMenu({ restoreFocus = false, apply = false } = {}) {
  if (!open.value && !restoreFocus) return;
  if (apply && props.multiple && !props.commitOnSelect && JSON.stringify(draft.value) !== JSON.stringify(selected.value)) publish([...draft.value]);
  open.value = false; request++; fetching.value = false; clearTimeout(timer);
  if (restoreFocus) { await nextTick(); restoring = true; trigger.value?.focus({ preventScroll: true }); restoring = false; }
}
function clickTrigger() {
  if (props.toggleOnClick && pointerWasOpen) closeMenu({ apply: true });
  else openMenu();
  pointerWasOpen = false;
}
function input(event) {
  if (!open.value) void openMenu();
  query.value = event.target.value; active.value = 0;
  if (props.fetchOptions) {
    request++; fetching.value = false; remote.value = []; clearTimeout(timer);
    timer = setTimeout(() => load(), 200);
  }
}
function choose(row) {
  if (!row || isDisabled(row)) return;
  cache.value.set(row.value, row);
  if (props.multiple) {
    const values = new Set(draft.value); values.has(row.value) ? values.delete(row.value) : values.add(row.value);
    draft.value = [...values]; if (props.commitOnSelect) publish([...draft.value]);
  } else { publish(row.value); closeMenu({ restoreFocus: true }); }
}
function clear() {
  if (props.disabled) return;
  draft.value = []; publish(props.multiple ? [] : ''); closeMenu({ restoreFocus: true });
}
function retry() { if (props.fetchOptions) load(page.value || 1); else emit('retry'); }
function outside(event) {
  if (open.value && !pickerContains(root.value, event.target)) closeMenu({ apply: true });
}
function keydown(event) {
  if (props.disabled || !pickerContains(root.value, event.target)) return;
  if (event.target.closest('.platform-picker-clear')) return;
  if (!open.value) {
    if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key) && (!props.searchable || event.key !== ' ')) { event.preventDefault(); openMenu(); }
    return;
  }
  if (event.key === 'Escape') { event.preventDefault(); event.stopImmediatePropagation(); closeMenu({ restoreFocus: true }); return; }
  if (event.key === 'Tab') {
    const footerActions = [...(footer.value?.querySelectorAll('button:not(:disabled), a[href], input:not(:disabled), [tabindex="0"]') || [])];
    const footerAction = footerActions[0];
    if (footerAction && event.target === trigger.value && !event.shiftKey) {
      event.preventDefault(); footerAction.focus(); return;
    }
    if (footer.value?.contains(event.target)) {
      if (event.shiftKey && event.target !== footerAction) return;
      if (!event.shiftKey && event.target !== footerActions.at(-1)) return;
      // The footer is teleported; return to the trigger's tab order when leaving it.
      restoring = true; trigger.value?.focus({ preventScroll: true }); restoring = false;
      if (event.shiftKey) { event.preventDefault(); return; }
    }
    closeMenu({ apply: true }); return;
  }
  if (event.target.closest('[data-picker-actions]')) return;
  if (!['ArrowDown','ArrowUp','Home','End','Enter'].includes(event.key)) return;
  event.preventDefault(); event.stopPropagation();
  const length = rows.value.length;
  if (event.key === 'ArrowDown') active.value = Math.min(length-1, active.value+1);
  if (event.key === 'ArrowUp') active.value = Math.max(0, active.value-1);
  if (event.key === 'Home') active.value = 0;
  if (event.key === 'End') active.value = Math.max(0, length-1);
  if (event.key === 'Enter') {
    if (props.freeValue && query.value.trim() && !rows.value.length) choose({ value: query.value.trim(), label: query.value.trim() });
    else choose(rows.value[active.value]);
  }
  nextTick(() => document.getElementById(optionId(active.value))?.scrollIntoView({ block: 'nearest' }));
}
function scrolled(event) {
  const el = event.target;
  if (hasMore.value && !busy.value && !errorText.value && el.scrollHeight-el.scrollTop-el.clientHeight < 48) load(page.value+1);
}
watch(() => props.fetchKey, () => {
  request++; clearTimeout(timer); fetching.value = false; remote.value = []; cache.value = new Map();
  if (open.value) load();
}, { flush: 'sync' });
watch(() => props.disabled, value => { if (value) closeMenu(); });
watch(() => props.modelValue, () => { if (props.commitOnSelect || !open.value) draft.value = props.multiple ? [...selected.value] : []; });
onMounted(() => {
  document.addEventListener('pointerdown', outside, true); document.addEventListener('focusin', outside, true);
  document.addEventListener('keydown', keydown, true); window.addEventListener('resize', schedulePosition);
  window.addEventListener('scroll', schedulePosition, true); window.visualViewport?.addEventListener('resize', schedulePosition); window.visualViewport?.addEventListener('scroll', schedulePosition);
});
onBeforeUnmount(() => {
  disposed = true; request++; clearTimeout(timer); cancelAnimationFrame(frame);
  document.removeEventListener('pointerdown', outside, true); document.removeEventListener('focusin', outside, true);
  document.removeEventListener('keydown', keydown, true); window.removeEventListener('resize', schedulePosition);
  window.removeEventListener('scroll', schedulePosition, true); window.visualViewport?.removeEventListener('resize', schedulePosition); window.visualViewport?.removeEventListener('scroll', schedulePosition);
});
defineExpose({ open, openMenu, closeMenu, menuRef: menu });
</script>

<template>
  <PlatformPickerFrame :ref="setRoot" class="platform-table-filter" :size="size" :invalid="invalid" :disabled="disabled" :selected="hasValue" :chevron="!(clearable && hasValue && !disabled)" :expanded="open">
      <input v-if="searchable && !multiple" :id="triggerId" ref="trigger" type="text" role="combobox" autocomplete="off"
        class="platform-picker-trigger" :value="open ? query : inputLabel" :placeholder="open ? searchPlaceholder : placeholder"
        :data-value="multiple ? selected.join(',') : selected[0]" :title="inputLabel || undefined" :aria-label="ariaLabel" :aria-expanded="open" :aria-controls="menuId" aria-autocomplete="list" aria-haspopup="listbox"
        :aria-activedescendant="open && rows.length ? optionId(active) : undefined" :aria-invalid="invalid || undefined"
        :aria-required="required || undefined" :aria-describedby="ariaDescribedby || undefined" :disabled="disabled"
        @pointerdown="pointerWasOpen = open" @focus="openMenu" @click="clickTrigger" @input="input" />
      <button v-else :id="triggerId" ref="trigger" type="button" role="combobox" class="platform-picker-trigger"
        :data-value="multiple ? selected.join(',') : selected[0]" :title="inputLabel || undefined" :aria-label="ariaLabel" :aria-expanded="open" :aria-controls="menuId" aria-haspopup="listbox"
        :aria-activedescendant="open && rows.length ? optionId(active) : undefined" :aria-required="required || undefined"
        :aria-invalid="invalid || undefined" :aria-describedby="ariaDescribedby || undefined" :disabled="disabled"
        @pointerdown="pointerWasOpen = open" @click="open ? closeMenu({ apply: true }) : openMenu()">
        {{ inputLabel || placeholder }}
      </button>
      <button v-if="clearable && hasValue && !disabled" type="button" class="platform-picker-clear" :aria-label="clearButtonLabel || `清除${ariaLabel}`" @mousedown.prevent @click.stop.prevent="clear"><X :size="14" /></button>
    <Teleport to="body">
      <div v-if="open" :id="menuId" ref="menu" class="platform-picker-menu platform-search-select-options warehouse-table-filter-menu" :class="[menuWidthClass, { 'has-footer': $slots.footer }]" :style="style" :data-platform-picker-trigger="triggerId" @scroll.capture="scrolled">
        <div class="platform-picker-body">
        <PlatformPickerFrame v-if="multiple && searchable" class="platform-picker-search" :size="size">
          <input ref="search" type="search" class="platform-picker-trigger" :value="query" :placeholder="searchPlaceholder" :aria-label="`搜索${ariaLabel}`" @input="input" />
        </PlatformPickerFrame>
        <div v-if="errorText" class="platform-picker-status" role="alert">{{ errorText }} <button type="button" @click="retry">重试</button></div>
        <div role="listbox" :aria-label="ariaLabel" :aria-multiselectable="multiple || undefined" :aria-busy="busy">
          <button v-for="(row, index) in rows" :id="optionId(index)" :key="row.value" type="button" role="option" tabindex="-1"
            class="platform-picker-option platform-search-select-option" :class="{ 'is-active': active === index, 'is-selected': (multiple ? draft : selected).includes(row.value) }"
            :aria-selected="(multiple ? draft : selected).includes(row.value)" :aria-disabled="isDisabled(row) || undefined" :data-value="row.value"
            :title="row.disabledReason || undefined" @mousedown.prevent @mouseenter="active = index" @click="choose(row)">
            <slot name="option" :option="row"><span><span class="platform-picker-label">{{ row.label }}</span><small v-if="row.description">{{ row.description }}</small></span></slot>
            <Check v-if="(multiple ? draft : selected).includes(row.value)" :size="15" aria-hidden="true" />
          </button>
        </div>
        <div v-if="busy" class="platform-picker-status" role="status"><LoaderCircle :size="15" class="platform-picker-spinner" />{{ loadingText }}</div>
        <div v-else-if="!errorText && !rows.length" class="platform-picker-status" role="status">{{ emptyText }}</div>
        <button v-if="freeValue && query.trim() && !rows.some(row => row.value === query.trim())" type="button" class="platform-picker-option" @mousedown.prevent @click="choose({ value: query.trim(), label: query.trim() })">使用“{{ query.trim() }}”</button>
        <div v-if="hasMore || (multiple && !commitOnSelect)" class="platform-picker-actions" data-picker-actions>
          <button v-if="hasMore" type="button" :disabled="busy" @click="load(page+1)">加载更多</button>
          <template v-if="multiple && !commitOnSelect"><button type="button" @click="closeMenu({ restoreFocus: true })">取消</button><button type="button" @click="closeMenu({ apply: true, restoreFocus: true })">完成</button></template>
        </div>
        </div>
        <div v-if="$slots.footer" ref="footer" class="platform-picker-footer" data-picker-actions><slot name="footer" :close="closeMenu" :query="query" /></div>
      </div>
    </Teleport>
  </PlatformPickerFrame>
</template>

<style scoped>
.platform-table-filter{min-width:0;width:100%;font:inherit;color:var(--wm-text,#475569)}
button.platform-picker-trigger{cursor:pointer}.platform-picker-trigger:disabled{cursor:not-allowed}.platform-picker-clear{position:absolute;right:3px;display:grid;place-items:center;width:26px;height:26px;border:0;border-radius:6px;background:transparent;color:var(--mj-text-muted,#64748b);cursor:pointer}.platform-picker-clear:hover{background:#e2e8f0}
.platform-picker-menu{position:fixed;box-sizing:border-box;overflow:auto;padding:5px;border:1px solid #cbd5e1;border-radius:8px;background:#fff;box-shadow:0 12px 28px rgb(15 23 42 / 16%);font:13px/1.4 Inter,system-ui,sans-serif;color:#475569}
.platform-picker-body{display:contents}.platform-picker-menu.has-footer{display:flex;flex-direction:column;overflow:hidden}.has-footer>.platform-picker-body{display:block;min-height:0;overflow:auto;overscroll-behavior:contain}.platform-picker-footer{flex:none;border-top:1px solid #e2e8f0;padding-top:5px;margin-top:5px;background:#fff}
.platform-picker-option{display:flex;align-items:center;justify-content:space-between;gap:8px;box-sizing:border-box;width:100%;padding:8px;border:0;border-radius:6px;background:#fff;color:inherit;font:inherit;text-align:left;cursor:pointer}.platform-picker-option>span{min-width:0}.platform-picker-label{display:block;overflow-wrap:anywhere}.platform-picker-option small{display:block;color:#64748b;font-weight:400}.platform-picker-option.is-active,.platform-picker-option:hover{background:#f1f5f9}.platform-picker-option.is-selected{background:#eff6ff;color:#1d4ed8}.platform-picker-option[aria-disabled=true]{opacity:.5;cursor:not-allowed}.platform-picker-option svg{flex-shrink:0}
.platform-picker-search{margin-bottom:5px}.platform-picker-status{display:flex;align-items:center;gap:7px;padding:9px;color:#64748b;overflow-wrap:anywhere}.platform-picker-status button,.platform-picker-actions button{border:0;background:#eff6ff;color:#1d4ed8;border-radius:6px;padding:6px 9px;font:inherit;cursor:pointer}.platform-picker-actions{display:flex;justify-content:flex-end;gap:7px;padding:5px;border-top:1px solid #e2e8f0}.platform-picker-spinner{animation:picker-spin 1s linear infinite}@keyframes picker-spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.platform-picker-spinner{animation:none}}
</style>
