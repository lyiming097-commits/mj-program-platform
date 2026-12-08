<script setup>
import { ChevronDown, X } from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, useSlots, watch } from "vue";
import { matchesDirectorySearchKeyword } from '@platform-ui/directory-search.js';
import { withEmployeeSearch, matchesEmployeeSearch } from './employee-search.js';

const props = defineProps({
  modelValue: { type: [String, Number, Boolean], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "输入搜索" },
  emptyText: { type: String, default: "无匹配选项" },
  remote: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  clearable: { type: Boolean, default: true },
  showArrow: { type: Boolean, default: true },
  alignRight: { type: Boolean, default: false },
  menuWidth: { type: String, default: "" },
  size: {
    type: String,
    default: "default",
    validator: (value) => ["compact", "default", "large"].includes(value),
  },
  invalid: { type: Boolean, default: false },
  ariaLabel: { type: String, default: "单选" },
  directorySearch: { type: Boolean, default: false },
  employeeDirectory: { type: Array, default: null },
});

const emit = defineEmits(["change", "update:modelValue", "search"]);
const slots = useSlots();
const hasMenuFooter = Boolean(slots['menu-footer']);

const rootRef = ref(null);
const inputRef = ref(null);
const menuRef = ref(null);
const open = ref(false);
const query = ref("");
watch([query, open], ([value, isOpen]) => { if (props.remote && isOpen) emit('search', value); });
const activeIndex = ref(0);
const menuPosition = ref({});
const controlId = useId();
const menuId = `${controlId}-crm-select-menu`;
const menuStyle = computed(() => ({
  ...(props.menuWidth ? { width: props.menuWidth } : {}),
  ...menuPosition.value,
}));

let positionFrame = 0;

const normalizedOptions = computed(() => (props.employeeDirectory === null ? props.options : withEmployeeSearch(props.options, props.employeeDirectory)).map((option) => {
  if (option && typeof option === "object") {
    const rawValue = option.value ?? "";
    const label = String(option.label ?? rawValue).trim();
    return {
      rawValue,
      valueKey: String(rawValue),
      label: label || String(rawValue),
      searchText: String(option.searchText ?? option.keywords ?? ""),
      disabled: Boolean(option.disabled),
      pinyin: option.pinyin,
      pinyinInitials: option.pinyinInitials,
      code: option.code,
      searchIds: option.searchIds,
      searchNames: option.searchNames,
      description: String(option.description || ''),
    };
  }
  return {
    rawValue: option,
    valueKey: String(option ?? ""),
    label: String(option ?? "").trim(),
    searchText: "",
    disabled: false,
  };
}).filter((option) => option.valueKey !== "" && option.label));

const selectedKey = computed(() => String(props.modelValue ?? ""));
const hasValue = computed(() => selectedKey.value !== "");
const selectedLabel = computed(() => (
  normalizedOptions.value.find((option) => option.valueKey === selectedKey.value)?.label
  || (hasValue.value ? selectedKey.value : "")
));
const inputValue = computed(() => (open.value ? query.value : selectedLabel.value));
const inputPlaceholder = computed(() => (open.value ? props.searchPlaceholder : props.placeholder));
const filteredOptions = computed(() => {
  if (props.remote) return props.loading ? [] : normalizedOptions.value;
  const keyword = query.value.trim().toLocaleLowerCase();
  if (!keyword) return normalizedOptions.value;
  if (props.employeeDirectory !== null) return normalizedOptions.value.filter(option => matchesEmployeeSearch(keyword, option));
  if (props.directorySearch) return normalizedOptions.value.filter(option => matchesDirectorySearchKeyword(keyword, {
    names: option.label, ids: [option.valueKey, option.code], pinyin: option.pinyin, pinyinInitials: option.pinyinInitials,
  }));
  return normalizedOptions.value.filter((option) => (
    option.label.toLocaleLowerCase().includes(keyword)
    || option.valueKey.toLocaleLowerCase().includes(keyword)
    || option.searchText.toLocaleLowerCase().includes(keyword)
  ));
});
const enabledFilteredOptions = computed(() => filteredOptions.value.filter((option) => !option.disabled));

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
  const maxWidth = Math.max(48, viewportWidth - gutter * 2);
  const measuredWidth = props.menuWidth
    ? menu.getBoundingClientRect().width
    : Math.max(rect.width, 144);
  const width = Math.min(Math.max(48, measuredWidth || rect.width), maxWidth, 320);
  const desiredHeight = Math.min(menu.scrollHeight || 252, 252);
  const spaceBelow = Math.max(0, viewportBottom - rect.bottom - gap - gutter);
  const spaceAbove = Math.max(0, rect.top - viewportTop - gap - gutter);
  const opensAbove = spaceBelow < Math.min(desiredHeight, 160) && spaceAbove > spaceBelow;
  const availableHeight = Math.max(48, opensAbove ? spaceAbove : spaceBelow);
  const renderedHeight = Math.min(desiredHeight, availableHeight);
  let left = props.alignRight ? rect.right - width : rect.left;
  left = Math.min(Math.max(left, viewportLeft + gutter), viewportRight - gutter - width);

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

function startPositionTracking() {
  window.addEventListener("resize", requestPositionUpdate);
  window.addEventListener("scroll", requestPositionUpdate, true);
  window.visualViewport?.addEventListener("resize", requestPositionUpdate);
  window.visualViewport?.addEventListener("scroll", requestPositionUpdate);
}

function stopPositionTracking() {
  window.removeEventListener("resize", requestPositionUpdate);
  window.removeEventListener("scroll", requestPositionUpdate, true);
  window.visualViewport?.removeEventListener("resize", requestPositionUpdate);
  window.visualViewport?.removeEventListener("scroll", requestPositionUpdate);
  if (positionFrame) window.cancelAnimationFrame(positionFrame);
  positionFrame = 0;
}

function emitValue(value) {
  emit("update:modelValue", value);
  emit("change", value);
}

async function openMenu() {
  if (props.disabled) return;
  if (!open.value) {
    query.value = "";
    activeIndex.value = 0;
    menuPosition.value = {};
    open.value = true;
    startPositionTracking();
  }
  await nextTick();
  updateMenuPosition();
  inputRef.value?.focus?.();
  inputRef.value?.select?.();
}

function closeMenu() {
  if (!open.value) return;
  open.value = false;
  query.value = "";
  activeIndex.value = 0;
  menuPosition.value = {};
  stopPositionTracking();
}

function selectOption(option) {
  if (!option || option.disabled) return;
  emitValue(option.rawValue);
  closeMenu();
}

function clearValue(event) {
  event?.preventDefault?.();
  event?.stopPropagation?.();
  if (props.disabled) return;
  emitValue("");
  closeMenu();
}

function handleInput(event) {
  query.value = event.target.value;
  if (!open.value) openMenu();
}

function moveActiveIndex(offset) {
  const count = enabledFilteredOptions.value.length;
  if (!count) return;
  activeIndex.value = (activeIndex.value + offset + count) % count;
}

function handleKeydown(event) {
  if (event.key === "ArrowDown") {
    event.preventDefault();
    if (!open.value) openMenu();
    else moveActiveIndex(1);
    return;
  }
  if (event.key === "ArrowUp") {
    event.preventDefault();
    if (!open.value) openMenu();
    else moveActiveIndex(-1);
    return;
  }
  if (event.key === "Enter" && open.value) {
    event.preventDefault();
    selectOption(enabledFilteredOptions.value[activeIndex.value]);
    return;
  }
  if (event.key === "Escape" && open.value) {
    event.preventDefault();
    closeMenu();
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
});

watch(enabledFilteredOptions, (options) => {
  if (activeIndex.value >= options.length) activeIndex.value = Math.max(0, options.length - 1);
  if (open.value) nextTick(requestPositionUpdate);
});

watch(() => [props.alignRight, props.menuWidth], () => {
  if (open.value) nextTick(requestPositionUpdate);
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handleDocumentFocusIn, true);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
  stopPositionTracking();
});
</script>

<template>
  <div
    ref="rootRef"
    class="crm-searchable-select"
    data-crm-filter-surface
    :class="[
      `crm-searchable-select--${size}`,
      {
        'is-active': hasValue,
        'is-open': open,
        'is-disabled': disabled,
        'is-invalid': invalid,
      },
    ]"
    @mousedown.stop
    @click.stop
  >
    <div class="crm-searchable-select__control">
      <input
        ref="inputRef"
        role="combobox"
        type="search"
        class="crm-searchable-select__input"
        :class="{ 'has-clear': clearable && hasValue && !open }"
        :value="inputValue"
        :placeholder="inputPlaceholder"
        :disabled="disabled"
        :aria-label="ariaLabel"
        :aria-expanded="open"
        :aria-controls="menuId"
        aria-autocomplete="list"
        aria-haspopup="listbox"
        autocomplete="off"
        @focus="openMenu"
        @click="openMenu"
        @input="handleInput"
        @keydown="handleKeydown"
      />
      <button
        v-if="clearable && hasValue && !open"
        type="button"
        class="crm-searchable-select__clear"
        :aria-label="`清除${ariaLabel}`"
        :title="`清除${ariaLabel}`"
        @mousedown.prevent
        @click="clearValue"
      >
        <X aria-hidden="true" />
      </button>
      <button
        v-if="showArrow"
        type="button"
        class="crm-searchable-select__arrow"
        :aria-label="open ? '收起选项' : '展开选项'"
        tabindex="-1"
        @mousedown.prevent
        @click="open ? closeMenu() : openMenu()"
      >
        <ChevronDown aria-hidden="true" />
      </button>
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        :id="hasMenuFooter ? undefined : menuId"
        ref="menuRef"
        class="crm-searchable-select__menu"
        :class="{ 'is-right-aligned': alignRight, 'has-footer': hasMenuFooter }"
        :style="menuStyle"
        :role="hasMenuFooter ? undefined : 'listbox'"
        :aria-label="hasMenuFooter ? undefined : ariaLabel"
        data-crm-filter-surface
        data-crm-overlay
        @mousedown.stop
        @click.stop
      >
        <div class="crm-searchable-select__options" :id="hasMenuFooter ? menuId : undefined" :role="hasMenuFooter ? 'listbox' : undefined" :aria-label="hasMenuFooter ? ariaLabel : undefined">
          <button
            v-for="(option, index) in filteredOptions"
            :key="`${option.valueKey}-${index}`"
            type="button"
            class="crm-searchable-select__option"
            :class="{
              'is-selected': option.valueKey === selectedKey,
              'is-highlighted': !option.disabled && enabledFilteredOptions[activeIndex]?.valueKey === option.valueKey,
            }"
            :disabled="option.disabled"
            role="option"
            :aria-selected="option.valueKey === selectedKey"
            @mouseenter="activeIndex = Math.max(0, enabledFilteredOptions.findIndex((item) => item === option))"
            @mousedown.prevent
            @click="selectOption(option)"
          >
            <span class="min-w-0"><span class="block">{{ option.label }}</span><small v-if="option.description" class="mt-0.5 block whitespace-normal text-xs font-normal leading-5 text-slate-500">{{ option.description }}</small></span>
          </button>
          <div v-if="!filteredOptions.length" class="crm-searchable-select__empty">
            {{ loading ? '正在搜索…' : emptyText }}
          </div>
        </div>
        <div v-if="hasMenuFooter" class="crm-searchable-select__footer"><slot name="menu-footer" :query="query" :close="closeMenu" /></div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.crm-searchable-select {
  position: relative;
  min-width: 0;
  color: #0f172a;
  font-size: 13px;
  letter-spacing: 0;
}

@layer components {
  .crm-searchable-select {
    width: 100%;
  }
}

.crm-searchable-select__control {
  display: flex;
  width: 100%;
  height: 32px;
  min-width: 0;
  align-items: center;
  overflow: hidden;
  border: 1px solid #dbe3ee;
  border-radius: 7px;
  background: #fff;
  transition: border-color 140ms ease, box-shadow 140ms ease, background-color 140ms ease;
}

.crm-searchable-select--compact .crm-searchable-select__control {
  height: 24px;
  border-radius: 5px;
}

.crm-searchable-select--large .crm-searchable-select__control {
  height: 36px;
}

.crm-searchable-select:not(.is-disabled) .crm-searchable-select__control:hover {
  border-color: #bfdbfe;
  box-shadow: 0 1px 4px rgb(15 23 42 / 6%);
}

.crm-searchable-select.is-open .crm-searchable-select__control,
.crm-searchable-select__control:focus-within {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
}

.crm-searchable-select.is-invalid .crm-searchable-select__control {
  border-color: #f87171;
  box-shadow: 0 0 0 2px rgb(254 202 202 / 55%);
}

.crm-searchable-select.is-disabled {
  cursor: not-allowed;
  opacity: 0.58;
}

.crm-searchable-select.is-disabled .crm-searchable-select__control {
  background: #f8fafc;
}

.crm-searchable-select__input {
  width: 100%;
  min-width: 0;
  height: 100%;
  flex: 1;
  border: 0;
  background: transparent;
  padding: 0 5px 0 9px;
  color: #0f172a;
  font: inherit;
  font-weight: 600;
  letter-spacing: 0;
  outline: none;
  text-align: left;
}

.crm-searchable-select--compact .crm-searchable-select__input {
  padding-right: 3px;
  padding-left: 5px;
  font-size: 12px;
}

.crm-searchable-select.is-active:not(.is-open) .crm-searchable-select__input {
  color: #2563eb;
  font-weight: 700;
}

.crm-searchable-select__input::-webkit-search-cancel-button {
  display: none;
}

.crm-searchable-select__input::placeholder {
  color: #94a3b8;
  font-weight: 600;
  opacity: 1;
}

.crm-searchable-select__input:disabled {
  cursor: not-allowed;
}

.crm-searchable-select__clear,
.crm-searchable-select__arrow {
  display: inline-flex;
  height: 100%;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border: 0;
  background: transparent;
  color: #94a3b8;
}

.crm-searchable-select__clear {
  width: 22px;
}

.crm-searchable-select__arrow {
  width: 27px;
  transition: color 140ms ease, transform 140ms ease;
}

.crm-searchable-select--compact .crm-searchable-select__clear {
  width: 14px;
}

.crm-searchable-select--compact .crm-searchable-select__arrow {
  width: 22px;
}

.crm-searchable-select__clear:hover,
.crm-searchable-select__arrow:hover {
  color: #475569;
}

.crm-searchable-select__clear svg {
  width: 13px;
  height: 13px;
}

.crm-searchable-select--compact .crm-searchable-select__clear svg {
  width: 11px;
  height: 11px;
}

.crm-searchable-select__arrow svg {
  width: 14px;
  height: 14px;
}

.crm-searchable-select.is-open .crm-searchable-select__arrow {
  transform: rotate(180deg);
}

.crm-searchable-select__menu {
  position: fixed;
  z-index: 10000;
  width: 144px;
  max-width: min(320px, calc(100vw - 24px));
  max-height: 252px;
  overflow-y: auto;
  overscroll-behavior: contain;
  border: 1px solid rgb(226 232 240 / 95%);
  border-radius: 8px;
  background: rgb(255 255 255 / 98%);
  padding: 4px;
  box-shadow: 0 12px 30px rgb(15 23 42 / 16%), 0 2px 8px rgb(15 23 42 / 6%);
  backdrop-filter: blur(8px);
}

.crm-searchable-select__menu.is-right-aligned {
  transform-origin: top right;
}

.crm-searchable-select__menu.has-footer { display: flex; flex-direction: column; overflow: hidden; }
.crm-searchable-select__menu.has-footer .crm-searchable-select__options { min-height: 0; overflow-y: auto; }
.crm-searchable-select__footer { flex: 0 0 auto; border-top: 1px solid #e2e8f0; padding-top: 4px; }

.crm-searchable-select__option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  border: 0;
  border-radius: 5px;
  background: transparent;
  padding: 7px 8px;
  color: #475569;
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0;
  line-height: 1.2;
  text-align: left;
  transition: background-color 140ms ease, color 140ms ease;
}

.crm-searchable-select__option > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.crm-searchable-select__option:hover,
.crm-searchable-select__option.is-highlighted {
  background: #eff6ff;
  color: #1d4ed8;
}

.crm-searchable-select__option.is-selected {
  background: #2563eb;
  color: #fff;
  box-shadow: 0 4px 10px rgb(37 99 235 / 22%);
}

.crm-searchable-select__option:disabled {
  cursor: not-allowed;
  opacity: 0.48;
}

.crm-searchable-select__empty {
  padding: 14px 10px;
  color: #94a3b8;
  font-size: 12px;
  text-align: center;
}
</style>
