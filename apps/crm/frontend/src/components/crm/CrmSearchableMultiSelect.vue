<script setup>
import { Check, X } from '@lucide/vue';
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue';
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
import { withEmployeeSearch, matchesEmployeeSearch } from './employee-search.js';

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  fixedValues: { type: Array, default: () => [] },
  touch: { type: Boolean, default: false },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: '请选择' },
  searchPlaceholder: { type: String, default: '输入搜索' },
  emptyText: { type: String, default: '无匹配选项' },
  disabled: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  ariaLabel: { type: String, default: '多选' },
  directorySearch: { type: Boolean, default: false },
  employeeDirectory: { type: Array, default: null },
  keepMenuInDialog: Boolean,
});

const emit = defineEmits(['change', 'update:modelValue']);
const rootRef = ref(null);
const inputRef = ref(null);
const menuRef = ref(null);
const open = ref(false);
const query = ref('');
const activeIndex = ref(0);
const menuPosition = ref({});
const controlId = useId();
const menuId = `${controlId}-crm-multi-select-menu`;
let positionFrame = 0;

const normalizedOptions = computed(() => (props.employeeDirectory === null ? props.options : withEmployeeSearch(props.options, props.employeeDirectory)).map(option => {
  if (option && typeof option === 'object') {
    const value = String(option.value ?? '').trim();
    return {
      value,
      label: String(option.label ?? value).trim() || value,
      searchText: String(option.searchText ?? option.keywords ?? ''),
      code: option.code,
      pinyin: option.pinyin,
      pinyinInitials: option.pinyinInitials,
      searchIds: option.searchIds,
      searchNames: option.searchNames,
      disabled: Boolean(option.disabled),
    };
  }
  const value = String(option ?? '').trim();
  return { value, label: value, searchText: '', disabled: false };
}).filter(option => option.value));

const selectedValues = computed(() => [
  ...new Set((Array.isArray(props.modelValue) ? props.modelValue : [])
    .map(value => String(value || '').trim())
    .filter(Boolean)),
]);
const selectedSet = computed(() => new Set(selectedValues.value));
const filteredOptions = computed(() => {
  const keyword = query.value.trim().toLocaleLowerCase('zh-CN');
  if (!keyword) return normalizedOptions.value;
  if (props.employeeDirectory !== null) return normalizedOptions.value.filter(option => matchesEmployeeSearch(keyword, option));
  if (props.directorySearch) return normalizedOptions.value.filter(option => matchesDirectorySearchKeyword(keyword, {
    names: option.label, ids: [option.value, option.code], pinyin: option.pinyin, pinyinInitials: option.pinyinInitials,
  }));
  return normalizedOptions.value.filter(option => [option.label, option.value, option.searchText]
    .some(value => value.toLocaleLowerCase('zh-CN').includes(keyword)));
});
const enabledFilteredOptions = computed(() => filteredOptions.value.filter(option => !option.disabled && !props.fixedValues.includes(option.value)));

function optionLabel(value) {
  return normalizedOptions.value.find(option => option.value === value)?.label || value;
}

function emitValue(value) {
  emit('update:modelValue', value);
  emit('change', value);
}

function startPositionTracking() {
  window.addEventListener('resize', requestPositionUpdate);
  window.addEventListener('scroll', requestPositionUpdate, true);
  window.visualViewport?.addEventListener('resize', requestPositionUpdate);
  window.visualViewport?.addEventListener('scroll', requestPositionUpdate);
}

function stopPositionTracking() {
  window.removeEventListener('resize', requestPositionUpdate);
  window.removeEventListener('scroll', requestPositionUpdate, true);
  window.visualViewport?.removeEventListener('resize', requestPositionUpdate);
  window.visualViewport?.removeEventListener('scroll', requestPositionUpdate);
  if (positionFrame) window.cancelAnimationFrame(positionFrame);
  positionFrame = 0;
}

function requestPositionUpdate() {
  if (!open.value || positionFrame) return;
  positionFrame = window.requestAnimationFrame(() => {
    positionFrame = 0;
    updateMenuPosition();
  });
}

function updateMenuPosition() {
  const root = rootRef.value;
  const menu = menuRef.value;
  if (!open.value || !root || !menu) return;
  const rect = root.getBoundingClientRect();
  if (rect.bottom < 0 || rect.top > window.innerHeight || rect.right < 0 || rect.left > window.innerWidth) {
    closeMenu();
    return;
  }

  const viewport = window.visualViewport;
  const viewportLeft = viewport?.offsetLeft || 0;
  const viewportTop = viewport?.offsetTop || 0;
  const viewportWidth = viewport?.width || window.innerWidth;
  const viewportHeight = viewport?.height || window.innerHeight;
  const viewportRight = viewportLeft + viewportWidth;
  const viewportBottom = viewportTop + viewportHeight;
  const gutter = 12;
  const gap = 5;
  const width = Math.min(Math.max(rect.width, 220), viewportWidth - gutter * 2);
  const desiredHeight = Math.min(menu.scrollHeight || 252, 252);
  const spaceBelow = Math.max(0, viewportBottom - rect.bottom - gap - gutter);
  const spaceAbove = Math.max(0, rect.top - viewportTop - gap - gutter);
  const opensAbove = spaceBelow < Math.min(desiredHeight, 160) && spaceAbove > spaceBelow;
  const availableHeight = Math.max(72, opensAbove ? spaceAbove : spaceBelow);
  const renderedHeight = Math.min(desiredHeight, availableHeight);
  const left = Math.min(Math.max(rect.left, viewportLeft + gutter), viewportRight - gutter - width);
  const top = opensAbove
    ? Math.max(viewportTop + gutter, rect.top - gap - renderedHeight)
    : Math.min(viewportBottom - gutter - renderedHeight, rect.bottom + gap);

  menuPosition.value = {
    left: `${Math.round(left)}px`,
    top: `${Math.round(top)}px`,
    width: `${Math.round(width)}px`,
    maxHeight: `${Math.round(Math.min(252, availableHeight))}px`,
  };
}

async function openMenu() {
  if (props.disabled || props.loading) return;
  if (!open.value) {
    open.value = true;
    activeIndex.value = 0;
    menuPosition.value = {};
    startPositionTracking();
  }
  await nextTick();
  updateMenuPosition();
  inputRef.value?.focus?.();
}

function closeMenu() {
  if (!open.value) return;
  open.value = false;
  query.value = '';
  activeIndex.value = 0;
  menuPosition.value = {};
  stopPositionTracking();
}

function toggleOption(option) {
  if (!option || option.disabled || props.disabled || props.fixedValues.includes(option.value)) return;
  const next = new Set(selectedValues.value);
  if (next.has(option.value)) next.delete(option.value);
  else next.add(option.value);
  emitValue([...next]);
  query.value = '';
  nextTick(() => {
    inputRef.value?.focus?.();
    requestPositionUpdate();
  });
}

function removeChoice(value) {
  if (props.disabled || props.fixedValues.includes(value)) return;
  emitValue(selectedValues.value.filter(item => item !== value));
  nextTick(() => inputRef.value?.focus?.());
}

function moveActiveIndex(offset) {
  const count = enabledFilteredOptions.value.length;
  if (!count) return;
  activeIndex.value = (activeIndex.value + offset + count) % count;
}

function handleKeydown(event) {
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (!open.value) openMenu();
    else moveActiveIndex(1);
    return;
  }
  if (event.key === 'ArrowUp') {
    event.preventDefault();
    if (!open.value) openMenu();
    else moveActiveIndex(-1);
    return;
  }
  if (event.key === 'Enter' && open.value) {
    event.preventDefault();
    toggleOption(enabledFilteredOptions.value[activeIndex.value]);
    return;
  }
  if (event.key === 'Escape' && open.value) {
    event.preventDefault();
    event.stopPropagation();
    closeMenu();
    return;
  }
  if (event.key === 'Backspace' && !query.value && selectedValues.value.length) {
    removeChoice(selectedValues.value[selectedValues.value.length - 1]);
  }
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target) && !menuRef.value?.contains(event.target)) closeMenu();
}

function handleDocumentFocusIn(event) {
  if (open.value && !rootRef.value?.contains(event.target) && !menuRef.value?.contains(event.target)) closeMenu();
}

watch(query, () => {
  activeIndex.value = 0;
  if (open.value) nextTick(requestPositionUpdate);
});

watch(enabledFilteredOptions, options => {
  if (activeIndex.value >= options.length) activeIndex.value = Math.max(0, options.length - 1);
});

watch(() => props.disabled, disabled => {
  if (disabled) closeMenu();
});

onMounted(() => {
  document.addEventListener('pointerdown', handleDocumentPointerDown, true);
  document.addEventListener('focusin', handleDocumentFocusIn, true);
});

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', handleDocumentPointerDown, true);
  document.removeEventListener('focusin', handleDocumentFocusIn, true);
  stopPositionTracking();
});
</script>

<template>
  <div
    ref="rootRef"
    class="crm-searchable-multi-select"
    :class="{ 'is-open': open, 'is-disabled': disabled, 'is-active': selectedValues.length, 'is-touch': touch }"
  >
    <div
      class="crm-searchable-multi-select__control"
      role="combobox"
      :aria-label="ariaLabel"
      :aria-expanded="open"
      :aria-controls="menuId"
      aria-haspopup="listbox"
      @click="openMenu"
    >
      <span v-for="value in selectedValues" :key="value" class="crm-searchable-multi-select__chip">
        <span>{{ optionLabel(value) }}</span>
        <button
          v-if="!fixedValues.includes(value)"
          type="button"
          class="crm-searchable-multi-select__remove"
          :disabled="disabled"
          :aria-label="`移除${optionLabel(value)}`"
          @click.stop="removeChoice(value)"
        >
          <X aria-hidden="true" />
        </button>
      </span>
      <input
        ref="inputRef"
        v-model="query"
        type="search"
        class="crm-searchable-multi-select__input"
        :disabled="disabled || loading"
        :placeholder="loading ? '正在加载' : selectedValues.length ? searchPlaceholder : placeholder"
        :aria-label="searchPlaceholder"
        :aria-expanded="open"
        :aria-controls="menuId"
        aria-autocomplete="list"
        autocomplete="off"
        @focus="openMenu"
        @keydown="handleKeydown"
      />
    </div>

    <Teleport to="body" :disabled="keepMenuInDialog">
      <div
        v-if="open"
        :id="menuId"
        ref="menuRef"
        class="crm-searchable-multi-select__menu"
        :class="{ 'is-touch': touch }"
        :style="menuPosition"
        role="listbox"
        :aria-label="ariaLabel"
        aria-multiselectable="true"
        data-crm-overlay
        @mousedown.stop
        @click.stop
      >
        <button
          v-for="option in filteredOptions"
          :key="option.value"
          type="button"
          class="crm-searchable-multi-select__option"
          :class="{
            'is-selected': selectedSet.has(option.value),
            'is-highlighted': !option.disabled && enabledFilteredOptions[activeIndex]?.value === option.value,
          }"
          :disabled="option.disabled || fixedValues.includes(option.value)"
          role="option"
          :aria-selected="selectedSet.has(option.value)"
          @mouseenter="activeIndex = Math.max(0, enabledFilteredOptions.findIndex(item => item === option))"
          @mousedown.prevent
          @click="toggleOption(option)"
        >
          <span class="crm-searchable-multi-select__check" :class="{ 'is-checked': selectedSet.has(option.value) }">
            <Check aria-hidden="true" />
          </span>
          <span class="crm-searchable-multi-select__option-label">{{ option.label }}</span>
        </button>
        <div v-if="!filteredOptions.length" class="crm-searchable-multi-select__empty">{{ emptyText }}</div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.crm-searchable-multi-select {
  width: 100%;
  min-width: 0;
  color: #0f172a;
  font-size: 13px;
  letter-spacing: 0;
}

.crm-searchable-multi-select__control {
  display: flex;
  width: 100%;
  min-height: 36px;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  border: 1px solid #dbe3ee;
  border-radius: 6px;
  background: #fff;
  padding: 4px 8px;
  cursor: text;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}

.crm-searchable-multi-select:not(.is-disabled) .crm-searchable-multi-select__control:hover {
  border-color: #bfdbfe;
}

.crm-searchable-multi-select.is-open .crm-searchable-multi-select__control,
.crm-searchable-multi-select__control:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
}

.crm-searchable-multi-select.is-disabled .crm-searchable-multi-select__control {
  cursor: not-allowed;
  background: #f8fafc;
  opacity: 0.68;
}

.crm-searchable-multi-select__chip {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 4px;
  border: 1px solid #dbeafe;
  border-radius: 6px;
  background: #eff6ff;
  padding: 1px 5px 1px 7px;
  color: #2563eb;
  font-size: 12px;
  font-weight: 700;
  line-height: 20px;
}

.crm-searchable-multi-select__remove {
  display: inline-flex;
  width: 16px;
  height: 16px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: #60a5fa;
}

.crm-searchable-multi-select__remove:not(:disabled):hover {
  background: #dbeafe;
  color: #1d4ed8;
}

.crm-searchable-multi-select__remove svg {
  width: 12px;
  height: 12px;
}

.crm-searchable-multi-select__input {
  width: 9rem;
  min-width: 7rem;
  height: 24px;
  flex: 1;
  border: 0;
  background: transparent;
  padding: 0 2px;
  color: #0f172a;
  font: inherit;
  font-weight: 600;
  outline: none;
}

.crm-searchable-multi-select__input::-webkit-search-cancel-button {
  display: none;
}

.crm-searchable-multi-select__input::placeholder {
  color: #94a3b8;
  font-weight: 600;
  opacity: 1;
}

.crm-searchable-multi-select__menu {
  position: fixed;
  z-index: 2147483000;
  overflow-y: auto;
  overscroll-behavior: contain;
  border: 1px solid rgb(226 232 240 / 95%);
  border-radius: 8px;
  background: rgb(255 255 255 / 98%);
  padding: 4px;
  box-shadow: 0 12px 30px rgb(15 23 42 / 16%), 0 2px 8px rgb(15 23 42 / 6%);
}

.crm-searchable-multi-select__option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 7px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  padding: 7px 8px;
  color: #475569;
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
  text-align: left;
}

.crm-searchable-multi-select__option:hover,
.crm-searchable-multi-select__option.is-highlighted {
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-searchable-multi-select__option.is-selected {
  background: #2563eb;
  color: #fff;
}

.crm-searchable-multi-select__option:disabled {
  cursor: not-allowed;
  opacity: 0.48;
}

.crm-searchable-multi-select__menu.is-touch .crm-searchable-multi-select__option {
  min-height: 40px;
  font-size: 14px;
}

.crm-searchable-multi-select__check {
  display: inline-flex;
  width: 15px;
  height: 15px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  background: #fff;
  color: transparent;
}

.crm-searchable-multi-select__check svg {
  width: 12px;
  height: 12px;
}

.crm-searchable-multi-select__option.is-selected .crm-searchable-multi-select__check {
  border-color: #fff;
  background: rgb(255 255 255 / 14%);
  color: #fff;
}

.crm-searchable-multi-select__option-label {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-searchable-multi-select__empty {
  padding: 14px 10px;
  color: #94a3b8;
  font-size: 12px;
  text-align: center;
}
</style>
