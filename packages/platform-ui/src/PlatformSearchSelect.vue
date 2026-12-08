<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, useSlots, watch } from "vue";
import { Check, LoaderCircle, X } from "@lucide/vue";
import PlatformTableFilterMenu from './PlatformTableFilterMenu.vue';

const props = defineProps({
  modelValue: { type: [String, Number], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "输入关键词搜索" },
  emptyText: { type: String, default: "暂无匹配选项" },
  loadingText: { type: String, default: "正在加载..." },
  ariaLabel: { type: String, default: "搜索选择" },
  inputId: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  required: { type: Boolean, default: false },
  ariaDescribedby: { type: String, default: "" },
  loading: { type: Boolean, default: false },
  menuZIndex: { type: [Number, String], default: 1300 },
  fetchOptions: { type: Function, default: null },
  fetchKey: { type: String, default: '' },
  selectedLabel: { type: String, default: '' },
  freeValue: Boolean,
  compact: Boolean,
  size: { type: String, default: '' },
  clearable: { type: Boolean, default: true },
  clearButtonLabel: { type: String, default: '' },
  optionDisabled: { type: Function, default: null },
  toggleOnClick: Boolean,
  searchable: { type: Boolean, default: true },
});

const emit = defineEmits(["change", "update:modelValue"]);
const slots = useSlots();
const enhanced = computed(() => Boolean(slots.option || slots.footer || props.fetchOptions || props.freeValue || props.selectedLabel || props.toggleOnClick || props.optionDisabled || props.size || props.compact));
const rootRef = ref(null);
const inputRef = ref(null);
const optionsRef = ref(null);
const open = ref(false);
const query = ref("");
const activeIndex = ref(0);
const optionsStyle = ref({});
const pickerId = useId();
const triggerId = computed(() => props.inputId || `${pickerId}-trigger`);
const listboxId = `${pickerId}-listbox`;
let focusOutTimer = null;

const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "").trim();
    const label = String(option.label ?? value).trim() || value;
    const description = String(option.description ?? "").trim();
    const searchText = String(option.searchText ?? "").trim();
    return value ? { value, label, description, searchText } : null;
  }
  const value = String(option ?? "").trim();
  return value ? { value, label: value } : null;
}).filter(Boolean));

const selectedValue = computed(() => String(props.modelValue ?? "").trim());
const selectedOption = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value) || null
));
const inputValue = computed(() => (open.value ? query.value : selectedOption.value?.label || ""));
const inputPlaceholder = computed(() => {
  if (open.value && selectedOption.value) return selectedOption.value.label;
  if (open.value) return props.searchPlaceholder;
  return props.loading ? props.loadingText : props.placeholder;
});
const filteredOptions = computed(() => {
  const keyword = query.value.trim().toLocaleLowerCase();
  if (!keyword) return normalizedOptions.value;
  return normalizedOptions.value.filter((option) => (
    option.label.toLocaleLowerCase().includes(keyword)
    || option.value.toLocaleLowerCase().includes(keyword)
    || option.searchText?.toLocaleLowerCase().includes(keyword)
  ));
});
const activeOptionId = computed(() => (
  open.value && filteredOptions.value[activeIndex.value]
    ? `${pickerId}-option-${activeIndex.value}`
    : undefined
));
const menuStyle = computed(() => {
  const requestedZIndex = Number(props.menuZIndex);
  return {
    ...optionsStyle.value,
    zIndex: String(Number.isFinite(requestedZIndex) ? Math.trunc(requestedZIndex) : 1300),
  };
});

function clampActiveIndex() {
  activeIndex.value = Math.min(
    activeIndex.value,
    Math.max(0, filteredOptions.value.length - 1),
  );
}

function updateOptionsPosition() {
  if (!open.value || !rootRef.value) return;
  const anchor = rootRef.value.getBoundingClientRect();
  const gap = 6;
  const viewportPadding = 12;
  const preferredHeight = 252;
  const spaceBelow = window.innerHeight - anchor.bottom - viewportPadding;
  const spaceAbove = anchor.top - viewportPadding;
  const openAbove = spaceBelow < 160 && spaceAbove > spaceBelow;
  const availableSpace = openAbove ? spaceAbove : spaceBelow;
  const maxHeight = Math.max(100, Math.min(preferredHeight, availableSpace - gap));
  const width = Math.min(anchor.width, window.innerWidth - viewportPadding * 2);
  const left = Math.min(
    Math.max(viewportPadding, anchor.left),
    Math.max(viewportPadding, window.innerWidth - width - viewportPadding),
  );
  optionsStyle.value = {
    left: `${left}px`,
    width: `${width}px`,
    maxHeight: `${maxHeight}px`,
  };
  if (openAbove) {
    optionsStyle.value.bottom = `${Math.max(viewportPadding, window.innerHeight - anchor.top + gap)}px`;
  } else {
    optionsStyle.value.top = `${Math.max(viewportPadding, anchor.bottom + gap)}px`;
  }
}

async function scrollActiveOptionIntoView() {
  await nextTick();
  if (!activeOptionId.value) return;
  document.getElementById(activeOptionId.value)?.scrollIntoView?.({ block: "nearest" });
}

async function openMenu() {
  if (props.disabled) return;
  window.clearTimeout(focusOutTimer);
  if (!open.value) {
    query.value = "";
    const selectedIndex = normalizedOptions.value.findIndex(
      (option) => option.value === selectedValue.value,
    );
    activeIndex.value = selectedIndex >= 0 ? selectedIndex : 0;
    open.value = true;
  }
  await nextTick();
  updateOptionsPosition();
  scrollActiveOptionIntoView();
}

async function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  window.clearTimeout(focusOutTimer);
  focusOutTimer = null;
  open.value = false;
  query.value = "";
  optionsStyle.value = {};
  if (restoreFocus && !props.disabled) {
    await nextTick();
    inputRef.value?.focus?.({ preventScroll: true });
  }
}

function selectOption(option) {
  if (props.disabled || !option?.value) return;
  emit("update:modelValue", option.value);
  emit("change", option.value);
  closeMenu({ restoreFocus: true });
}

function clearSelection() {
  if (props.disabled) return;
  emit("update:modelValue", "");
  emit("change", "");
  query.value = "";
  activeIndex.value = 0;
  nextTick(() => inputRef.value?.focus?.({ preventScroll: true }));
}

function handleInput(event) {
  query.value = event.target.value;
  activeIndex.value = 0;
  if (!open.value) open.value = true;
  nextTick(updateOptionsPosition);
}

function handleKeydown(event) {
  if (event.key === "ArrowDown") {
    event.preventDefault();
    if (!open.value) {
      openMenu();
      return;
    }
    activeIndex.value = Math.max(
      0,
      Math.min(filteredOptions.value.length - 1, activeIndex.value + 1),
    );
    scrollActiveOptionIntoView();
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    activeIndex.value = Math.max(0, activeIndex.value - 1);
    scrollActiveOptionIntoView();
  } else if (event.key === "Enter" && open.value) {
    event.preventDefault();
    const option = filteredOptions.value[activeIndex.value];
    if (option) selectOption(option);
  }
}

function handleEscape(event) {
  if (!open.value) return;
  event.preventDefault();
  event.stopPropagation();
  closeMenu({ restoreFocus: true });
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !optionsRef.value?.contains(event.target)
  ) closeMenu();
}

function handleFocusOut() {
  window.clearTimeout(focusOutTimer);
  focusOutTimer = window.setTimeout(() => {
    focusOutTimer = null;
    if (
      open.value
      && !rootRef.value?.contains(document.activeElement)
      && !optionsRef.value?.contains(document.activeElement)
    ) closeMenu();
  }, 0);
}

watch(filteredOptions, () => {
  clampActiveIndex();
  scrollActiveOptionIntoView();
});
watch(() => props.disabled, (disabled) => {
  if (disabled) closeMenu();
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  window.addEventListener("resize", updateOptionsPosition);
  window.addEventListener("scroll", updateOptionsPosition, true);
});
onBeforeUnmount(() => {
  window.clearTimeout(focusOutTimer);
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  window.removeEventListener("resize", updateOptionsPosition);
  window.removeEventListener("scroll", updateOptionsPosition, true);
});
</script>

<template>
  <PlatformTableFilterMenu v-if="enhanced" v-bind="props" mode="search" :size="compact ? 'compact' : size || 'filter'" :searchable="searchable" commit-on-select @update:model-value="emit('update:modelValue', $event)" @change="emit('change', $event)">
    <template v-if="$slots.option" #option="scope"><slot name="option" v-bind="scope" /></template>
    <template v-if="$slots.footer" #footer="scope"><slot name="footer" v-bind="scope" /></template>
  </PlatformTableFilterMenu>
  <div
    v-else
    ref="rootRef"
    class="platform-search-select"
    @click.stop
    @focusout="handleFocusOut"
    @keydown.esc="handleEscape"
  >
    <div
      class="platform-search-select-trigger"
      :class="{
        'is-active': Boolean(selectedOption),
        'is-open': open,
        'is-invalid': invalid,
        'is-disabled': disabled,
        'has-clear': Boolean(selectedOption && !disabled && clearable),
      }"
    >
      <input
        :id="triggerId"
        ref="inputRef"
        type="search"
        :value="inputValue"
        class="platform-search-select-input"
        :placeholder="inputPlaceholder"
        autocomplete="off"
        role="combobox"
        aria-autocomplete="list"
        aria-haspopup="listbox"
        :aria-label="ariaLabel"
        :aria-expanded="open"
        :aria-controls="listboxId"
        :aria-activedescendant="activeOptionId"
        :aria-invalid="invalid || undefined"
        :aria-required="required || undefined"
        :aria-describedby="ariaDescribedby || undefined"
        :disabled="disabled"
        @focus="openMenu"
        @input="handleInput"
        @keydown="handleKeydown"
      />
      <button
        v-if="selectedOption && !disabled && clearable"
        type="button"
        class="platform-search-select-clear"
        :aria-label="clearButtonLabel || `清空${ariaLabel}`"
        @mousedown.prevent
        @click.stop="clearSelection"
      >
        <X :size="14" />
      </button>
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        :id="listboxId"
        :data-platform-picker-trigger="triggerId"
        ref="optionsRef"
        class="platform-search-select-options"
        :style="menuStyle"
        role="listbox"
        :aria-label="ariaLabel"
      >
        <button
          v-for="(option, index) in filteredOptions"
          :id="`${pickerId}-option-${index}`"
          :key="option.value"
          type="button"
          tabindex="-1"
          class="platform-search-select-option"
          :class="{
            'is-active': activeIndex === index,
            'is-selected': selectedValue === option.value,
          }"
          role="option"
          :aria-selected="selectedValue === option.value"
          @mousedown.prevent
          @mouseenter="activeIndex = index"
          @click="selectOption(option)"
        >
          <span class="platform-search-select-option-label" :title="option.label">{{ option.label }}</span>
          <span v-if="option.description" class="platform-search-select-option-description" :title="option.description">{{ option.description }}</span>
          <Check v-if="selectedValue === option.value" :size="15" aria-hidden="true" />
        </button>
        <div v-if="loading" class="platform-search-select-status" role="status">
          <LoaderCircle :size="16" class="platform-search-select-spinner" />
          {{ loadingText }}
        </div>
        <div v-else-if="!filteredOptions.length" class="platform-search-select-status">
          {{ emptyText }}
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.platform-search-select {
  position: relative;
  width: 100%;
}

.platform-search-select-trigger {
  position: relative;
  height: 44px;
  width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #fff;
  color: #475569;
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}

.platform-search-select-trigger:hover:not(.is-disabled) {
  border-color: #93c5fd;
}

.platform-search-select-trigger:focus-within,
.platform-search-select-trigger.is-open {
  border-color: #60a5fa;
  box-shadow: 0 0 0 3px rgba(147, 197, 253, 0.35);
}

.platform-search-select-trigger.is-invalid {
  border-color: #f87171;
}

.platform-search-select-trigger.is-disabled {
  cursor: not-allowed;
  background: #f8fafc;
  color: #94a3b8;
}

.platform-search-select-input {
  display: block;
  height: 100%;
  width: 100%;
  box-sizing: border-box;
  border: 0;
  background: transparent;
  color: #0f172a;
  font: inherit;
  font-size: 14px;
  outline: 0;
  padding: 0 12px;
}

.platform-search-select-trigger.has-clear .platform-search-select-input {
  padding-right: 42px;
}

.platform-search-select-input::placeholder {
  color: #94a3b8;
}

.platform-search-select-input::-webkit-search-cancel-button,
.platform-search-select-input::-webkit-search-decoration {
  appearance: none;
}

.platform-search-select-input:disabled {
  cursor: not-allowed;
}

.platform-search-select-clear {
  position: absolute;
  top: 50%;
  right: 7px;
  display: inline-flex;
  height: 28px;
  width: 28px;
  align-items: center;
  justify-content: center;
  transform: translateY(-50%);
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
}

.platform-search-select-clear:hover,
.platform-search-select-clear:focus-visible {
  background: #f1f5f9;
  color: #475569;
}

.platform-search-select-options {
  position: fixed;
  z-index: 1300;
  box-sizing: border-box;
  max-width: calc(100vw - 24px);
  overflow-y: auto;
  padding: 6px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 16px 34px rgba(15, 23, 42, 0.16), 0 3px 10px rgba(37, 99, 235, 0.08);
}

.platform-search-select-option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  border: 0;
  border-radius: 6px;
  padding: 9px 10px;
  background: transparent;
  color: #475569;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.2;
  text-align: left;
  cursor: pointer;
}

.platform-search-select-option:hover,
.platform-search-select-option.is-active:not(.is-selected) {
  background: #eff6ff;
  color: #1d4ed8;
}

.platform-search-select-option.is-selected {
  background: #2563eb;
  color: #fff;
}

.platform-search-select-option-label {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: inherit;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-search-select-option-description {
  min-width: 0;
  max-width: 60%;
  flex: 0 1 auto;
  overflow: hidden;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 400;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.platform-search-select-option.is-selected .platform-search-select-option-description {
  color: #e2e8f0;
}

.platform-search-select-status {
  display: flex;
  min-height: 72px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
}

.platform-search-select-spinner {
  color: #2563eb;
  animation: platform-search-select-spin 0.9s linear infinite;
}

@keyframes platform-search-select-spin {
  to { transform: rotate(360deg); }
}
</style>
