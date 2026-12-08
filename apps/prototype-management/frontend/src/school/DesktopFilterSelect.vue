<!-- Adapted from mj_prototype_proposal/frontend/src/ui/PlatformSearchSelect.vue.
     App-local list filter variant; edit forms keep platform controls. -->
<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, LoaderCircle, X } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";

const props = defineProps({
  directorySearch: { type: Boolean, default: false },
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
  menuZIndex: { type: [Number, String], default: 90 },
});

const emit = defineEmits(["change", "update:modelValue"]);
const rootRef = ref(null);
const inputRef = ref(null);
const optionsRef = ref(null);
const open = ref(false);
const composing = ref(false);
const query = ref("");
const activeIndex = ref(0);
const optionsStyle = ref({});
const pickerId = useId();
const listboxId = `${pickerId}-listbox`;
let focusOutTimer = null;
let restoringFocus = false;

const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "").trim();
    const label = String(option.label ?? value).trim() || value;
    const description = String(option.description ?? "").trim();
    const searchText = String(option.searchText ?? "").trim();
    return value ? { value, label, description, searchText, pinyin: option.pinyin, pinyinInitials: option.pinyinInitials } : null;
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
  if (props.directorySearch) return normalizedOptions.value.filter(option => matchesDirectorySearchKeyword(keyword, { names: option.label, ids: option.value, pinyin: option.pinyin, pinyinInitials: option.pinyinInitials }));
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
    zIndex: String(Number.isFinite(requestedZIndex) ? Math.trunc(requestedZIndex) : 90),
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
  if (!rootRef.value.getClientRects().length || rootRef.value.closest('[inert], [aria-hidden="true"]')) {
    closeMenu();
    return;
  }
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
  if (isDisabled()) return;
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

function isDisabled() {
  return props.disabled || inputRef.value?.matches(":disabled") || Boolean(rootRef.value?.closest('[inert], [aria-hidden="true"]'));
}

function handleHistoryChange() { closeMenu(); }

function handleFocus() {
  if (!restoringFocus) openMenu();
}

async function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  window.clearTimeout(focusOutTimer);
  focusOutTimer = null;
  open.value = false;
  query.value = "";
  optionsStyle.value = {};
  if (restoreFocus && !isDisabled()) {
    await nextTick();
    // Restoring focus must not reopen the menu we just closed.
    restoringFocus = true;
    inputRef.value?.focus?.({ preventScroll: true });
    restoringFocus = false;
  }
}

function selectOption(option) {
  if (isDisabled() || !option?.value) return;
  if (option.value !== selectedValue.value) {
    emit("update:modelValue", option.value);
    emit("change", option.value);
  }
  closeMenu({ restoreFocus: true });
}

async function clearSelection() {
  if (isDisabled()) return;
  emit("update:modelValue", "");
  emit("change", "");
  query.value = "";
  activeIndex.value = 0;
  await nextTick();
  inputRef.value?.focus?.({ preventScroll: true });
  openMenu();
}

function handleInput(event) {
  if (isDisabled()) return;
  query.value = event.target.value;
  activeIndex.value = 0;
  if (!open.value) open.value = true;
  nextTick(updateOptionsPosition);
}

function handleKeydown(event) {
  if (isDisabled() || composing.value || event.isComposing || event.keyCode === 229) return;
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
    if (!open.value) {
      openMenu();
      return;
    }
    activeIndex.value = Math.max(0, activeIndex.value - 1);
    scrollActiveOptionIntoView();
  } else if (open.value && !query.value && ["Home", "End"].includes(event.key)) {
    event.preventDefault();
    activeIndex.value = event.key === "Home" ? 0 : Math.max(0, filteredOptions.value.length - 1);
    scrollActiveOptionIntoView();
  } else if (event.key === "Enter" && open.value) {
    event.preventDefault();
    const option = filteredOptions.value[activeIndex.value];
    if (option) selectOption(option);
  }
}

function handleEscape(event) {
  if (composing.value || event.isComposing || event.keyCode === 229) {
    event.stopPropagation();
    return;
  }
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
  window.addEventListener("popstate", handleHistoryChange);
  window.addEventListener("resize", updateOptionsPosition);
  window.addEventListener("scroll", updateOptionsPosition, true);
});
onBeforeUnmount(() => {
  window.clearTimeout(focusOutTimer);
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  window.removeEventListener("popstate", handleHistoryChange);
  window.removeEventListener("resize", updateOptionsPosition);
  window.removeEventListener("scroll", updateOptionsPosition, true);
});
</script>

<template>
  <div
    ref="rootRef"
    class="platform-search-select school-filter-select"
    @click.stop
    @focusout="handleFocusOut"
    @keydown.esc="handleEscape"
  >
    <div
      class="school-filter-select-trigger"
      :class="{
        'is-active': Boolean(selectedOption),
        'is-open': open,
        'is-invalid': invalid,
        'is-disabled': disabled,
        'has-clear': Boolean(selectedOption && !disabled),
      }"
    >
      <input
        :id="inputId || undefined"
        ref="inputRef"
        type="search"
        :value="inputValue"
        class="school-filter-select-input"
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
        @focus="handleFocus"
        @click="openMenu"
        @input="handleInput"
        @keydown="handleKeydown"
        @compositionstart="composing = true"
        @compositionend="composing = false"
      />
      <button
        v-if="selectedOption && !disabled"
        type="button"
        class="platform-search-select-clear school-filter-select-clear"
        :aria-label="`清空${ariaLabel}`"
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
        ref="optionsRef"
        class="school-filter-select-options"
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
          class="school-filter-select-option"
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
          <span class="school-filter-select-option-label" :title="option.label">{{ option.label }}</span>
          <span v-if="option.description" class="school-filter-select-option-description" :title="option.description">{{ option.description }}</span>
          <Check v-if="selectedValue === option.value" :size="15" aria-hidden="true" />
        </button>
        <div v-if="loading" class="school-filter-select-status" role="status">
          <LoaderCircle :size="16" class="school-filter-select-spinner" />
          {{ loadingText }}
        </div>
        <div v-else-if="!filteredOptions.length" class="school-filter-select-status" role="status">
          {{ emptyText }}
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.school-filter-select {
  position: relative;
  width: 100%;
  container-type: inline-size;
}

.school-filter-select-trigger {
  position: relative;
  height: var(--mj-field-height, 44px);
  width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  border: 1px solid var(--mj-field-border, #cbd5e1);
  border-radius: var(--mj-field-radius, 8px);
  background: var(--mj-field-background, #fff);
  color: var(--mj-field-text, #475569);
  font-size: var(--mj-field-font-size, inherit);
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}

.school-filter-select-trigger:hover:not(.is-disabled, .is-invalid, .is-open, :focus-within) {
  border-color: var(--mj-field-hover-border, #93c5fd);
}

.school-filter-select-trigger:focus-within,
.school-filter-select-trigger.is-open {
  border-color: var(--mj-field-focus-border, #60a5fa);
  box-shadow: var(--mj-field-focus-shadow, 0 0 0 3px rgba(147, 197, 253, 0.35));
}

.school-filter-select-trigger.is-invalid {
  border-color: var(--mj-field-invalid-border, #f87171);
}

.school-filter-select-trigger.is-disabled {
  cursor: not-allowed;
  background: #f8fafc;
  color: #94a3b8;
}

.school-filter-select-input {
  display: block;
  height: 100%;
  width: 100%;
  box-sizing: border-box;
  border: 0;
  background: transparent;
  color: var(--mj-field-text, #0f172a);
  font: inherit;
  font-size: var(--mj-field-font-size, 14px);
  outline: 0;
  padding: 0 var(--mj-field-padding-x, 12px);
}

.school-filter-select-trigger.has-clear .school-filter-select-input {
  padding-right: var(--school-filter-clear-padding, 42px);
}

.school-filter-select-input::placeholder {
  color: #94a3b8;
}

.school-filter-select-input::-webkit-search-cancel-button,
.school-filter-select-input::-webkit-search-decoration {
  appearance: none;
}

.school-filter-select-input:disabled {
  cursor: not-allowed;
}

.school-filter-select-clear {
  position: absolute;
  top: 50%;
  right: var(--school-filter-clear-offset, 7px);
  display: inline-flex;
  height: var(--school-filter-clear-size, 28px);
  width: var(--school-filter-clear-size, 28px);
  align-items: center;
  justify-content: center;
  transform: translateY(-50%);
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
}

.school-filter-select-clear:hover,
.school-filter-select-clear:focus-visible {
  background: #f1f5f9;
  color: #475569;
}

/* Narrow owner columns still need an unobstructed input and a separate clear action. */
@container (max-width: 80px) {
  .school-filter-select-trigger {
    --school-filter-clear-size: 20px;
    --school-filter-clear-offset: 4px;
    --school-filter-clear-padding: 28px;
  }
}

.school-filter-select-options {
  position: fixed;
  z-index: 90;
  box-sizing: border-box;
  max-width: calc(var(--prototype-desktop-width) - 24px);
  overflow-y: auto;
  padding: 6px;
  border: 1px solid rgba(203, 213, 225, 0.95);
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 16px 34px rgba(15, 23, 42, 0.16), 0 3px 10px rgba(37, 99, 235, 0.08);
}

.school-filter-select-option {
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

.school-filter-select-option:hover,
.school-filter-select-option.is-active:not(.is-selected) {
  background: #eff6ff;
  color: #1d4ed8;
}

.school-filter-select-option.is-selected {
  background: #2563eb;
  color: #fff;
}

.school-filter-select-option-label {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: inherit;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.school-filter-select-option-description {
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

.school-filter-select-option.is-selected .school-filter-select-option-description {
  color: #e2e8f0;
}

.school-filter-select-status {
  display: flex;
  min-height: 72px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
}

.school-filter-select-spinner {
  color: #2563eb;
  animation: school-filter-select-spin 0.9s linear infinite;
}

@keyframes school-filter-select-spin {
  to { transform: rotate(360deg); }
}
</style>
