<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { LoaderCircle, X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: [String, Number], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "输入关键词搜索" },
  emptyText: { type: String, default: "无匹配选项" },
  loadingText: { type: String, default: "正在加载..." },
  searchable: { type: Boolean, default: true },
  clearable: { type: Boolean, default: true },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  required: { type: Boolean, default: false },
  alignRight: { type: Boolean, default: false },
  menuMinWidth: { type: Number, default: 0 },
  inputId: { type: String, default: "" },
  dataAiField: { type: String, default: "" },
  ariaLabel: { type: String, default: "下拉单选" },
  ariaDescribedby: { type: String, default: "" },
});

const emit = defineEmits(["change", "update:modelValue"]);

const rootRef = ref(null);
const inputRef = ref(null);
const menuRef = ref(null);
const open = ref(false);
const query = ref("");
const activeIndex = ref(0);
const menuStyle = ref({});
const controlId = useId();
const listboxId = `${controlId}-order-form-select-listbox`;
let focusOutTimer = null;
let suppressOpenOnFocus = false;

const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "").trim();
    const label = String(option.label ?? value).trim() || value;
    return value ? { value, label } : null;
  }
  const value = String(option ?? "").trim();
  return value ? { value, label: value } : null;
}).filter(Boolean));

const selectedValue = computed(() => String(props.modelValue ?? "").trim());
const selectedOption = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value) || null
));
const selectedLabel = computed(() => selectedOption.value?.label || selectedValue.value);
const inputValue = computed(() => (open.value ? query.value : selectedLabel.value));
const inputPlaceholder = computed(() => {
  if (props.loading && !normalizedOptions.value.length) return props.loadingText;
  if (open.value && selectedLabel.value) return selectedLabel.value;
  if (open.value && props.searchable) return props.searchPlaceholder;
  return props.placeholder;
});
const filteredOptions = computed(() => {
  const keyword = query.value.trim().toLocaleLowerCase();
  if (!props.searchable || !keyword) return normalizedOptions.value;
  return normalizedOptions.value.filter((option) => (
    option.label.toLocaleLowerCase().includes(keyword)
    || option.value.toLocaleLowerCase().includes(keyword)
  ));
});
const activeOptionId = computed(() => (
  open.value && filteredOptions.value[activeIndex.value]
    ? `${controlId}-order-form-select-option-${activeIndex.value}`
    : undefined
));

function updateMenuPosition() {
  if (!open.value || !rootRef.value?.getBoundingClientRect) return;
  const anchor = rootRef.value.getBoundingClientRect();
  const viewportWidth = Math.max(320, window.innerWidth || 320);
  const viewportHeight = Math.max(320, window.innerHeight || 640);
  const viewportPadding = 8;
  const gap = 5;
  const width = Math.min(
    Math.max(anchor.width, Number(props.menuMinWidth) || 0),
    viewportWidth - viewportPadding * 2,
  );
  const estimatedRows = props.loading || !filteredOptions.value.length
    ? 2
    : Math.min(7, filteredOptions.value.length);
  const estimatedHeight = Math.min(252, Math.max(44, estimatedRows * 31 + 8));
  const spaceBelow = viewportHeight - anchor.bottom - viewportPadding;
  const spaceAbove = anchor.top - viewportPadding;
  const openAbove = spaceBelow < Math.min(160, estimatedHeight) && spaceAbove > spaceBelow;
  const availableSpace = openAbove ? spaceAbove : spaceBelow;
  const maxHeight = Math.max(44, Math.min(252, availableSpace - gap));
  const preferredLeft = props.alignRight ? anchor.right - width : anchor.left;
  const left = Math.min(
    Math.max(viewportPadding, preferredLeft),
    viewportWidth - width - viewportPadding,
  );
  const top = openAbove
    ? anchor.top - Math.min(estimatedHeight, maxHeight) - gap
    : anchor.bottom + gap;
  menuStyle.value = {
    top: `${Math.round(Math.max(viewportPadding, top))}px`,
    left: `${Math.round(left)}px`,
    width: `${Math.round(width)}px`,
    maxHeight: `${Math.round(maxHeight)}px`,
  };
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
  updateMenuPosition();
  scrollActiveOptionIntoView();
}

async function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  window.clearTimeout(focusOutTimer);
  focusOutTimer = null;
  open.value = false;
  query.value = "";
  menuStyle.value = {};
  if (restoreFocus && !props.disabled) {
    await nextTick();
    suppressOpenOnFocus = true;
    try {
      inputRef.value?.focus?.({ preventScroll: true });
    } finally {
      suppressOpenOnFocus = false;
    }
  }
}

function handleInputFocus() {
  if (suppressOpenOnFocus) return;
  openMenu();
}

function selectOption(option) {
  if (props.disabled || !option?.value) return;
  emit("update:modelValue", option.value);
  emit("change", option.value);
  closeMenu({ restoreFocus: true });
}

function clearSingleChoice() {
  if (props.disabled || !props.clearable) return;
  emit("update:modelValue", "");
  emit("change", "");
  query.value = "";
  activeIndex.value = 0;
  nextTick(() => inputRef.value?.focus?.({ preventScroll: true }));
}

function handleInput(event) {
  if (!props.searchable || props.disabled) return;
  query.value = event.target.value;
  activeIndex.value = 0;
  if (!open.value) open.value = true;
  nextTick(updateMenuPosition);
}

function moveActiveIndex(offset) {
  if (!filteredOptions.value.length) return;
  activeIndex.value = (
    activeIndex.value + offset + filteredOptions.value.length
  ) % filteredOptions.value.length;
  scrollActiveOptionIntoView();
}

function handleKeydown(event) {
  if (event.key === "Escape" && open.value) {
    event.preventDefault();
    event.stopPropagation();
    closeMenu({ restoreFocus: true });
    return;
  }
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
  if (event.key === "Home" && open.value) {
    event.preventDefault();
    activeIndex.value = 0;
    scrollActiveOptionIntoView();
    return;
  }
  if (event.key === "End" && open.value) {
    event.preventDefault();
    activeIndex.value = Math.max(0, filteredOptions.value.length - 1);
    scrollActiveOptionIntoView();
    return;
  }
  if (event.key === "Enter" && open.value) {
    event.preventDefault();
    const option = filteredOptions.value[activeIndex.value];
    if (option) selectOption(option);
  }
}

function handleClearKeydown(event) {
  if (event.key !== "Escape" || !open.value) return;
  event.preventDefault();
  event.stopPropagation();
  closeMenu({ restoreFocus: true });
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !menuRef.value?.contains(event.target)
  ) closeMenu();
}

function handleFocusOut() {
  window.clearTimeout(focusOutTimer);
  focusOutTimer = window.setTimeout(() => {
    focusOutTimer = null;
    if (
      open.value
      && !rootRef.value?.contains(document.activeElement)
      && !menuRef.value?.contains(document.activeElement)
    ) closeMenu();
  }, 0);
}

watch(filteredOptions, () => {
  activeIndex.value = Math.min(
    activeIndex.value,
    Math.max(0, filteredOptions.value.length - 1),
  );
  nextTick(updateMenuPosition);
});
watch(() => props.disabled, (disabled) => {
  if (disabled) closeMenu();
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  window.addEventListener("resize", updateMenuPosition);
  window.addEventListener("scroll", updateMenuPosition, true);
});

onBeforeUnmount(() => {
  window.clearTimeout(focusOutTimer);
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  window.removeEventListener("resize", updateMenuPosition);
  window.removeEventListener("scroll", updateMenuPosition, true);
});
</script>

<template>
  <div
    ref="rootRef"
    class="order-form-select app-detail-picker"
    data-ai-component="order-form-select"
    @click.stop
    @focusout="handleFocusOut"
  >
    <div
      class="app-detail-combo"
      :class="{
        'is-active': Boolean(selectedValue),
        'is-open': open,
        'is-invalid': invalid,
        'is-disabled': disabled,
      }"
    >
      <input
        :id="inputId || undefined"
        ref="inputRef"
        type="search"
        :value="inputValue"
        class="app-detail-combo-input"
        :class="{ 'has-clear': clearable && selectedValue && !disabled }"
        :placeholder="inputPlaceholder"
        :readonly="!searchable"
        :disabled="disabled"
        :required="required"
        :data-ai-field="dataAiField || undefined"
        autocomplete="off"
        role="combobox"
        aria-autocomplete="list"
        aria-haspopup="listbox"
        :aria-label="ariaLabel"
        :aria-describedby="ariaDescribedby || undefined"
        :aria-expanded="open"
        :aria-controls="listboxId"
        :aria-activedescendant="activeOptionId"
        :aria-invalid="invalid || undefined"
        @focus="handleInputFocus"
        @click="openMenu"
        @input="handleInput"
        @keydown="handleKeydown"
      />
      <button
        v-if="clearable && selectedValue && !disabled"
        type="button"
        class="app-detail-combo-clear"
        :aria-label="`清空${ariaLabel}`"
        @mousedown.prevent
        @click.stop="clearSingleChoice"
        @keydown="handleClearKeydown"
      >
        <X aria-hidden="true" />
      </button>
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        :id="listboxId"
        ref="menuRef"
        class="app-detail-select-menu"
        :style="menuStyle"
        role="listbox"
        :aria-label="ariaLabel"
      >
        <button
          v-for="(option, index) in filteredOptions"
          :id="`${controlId}-order-form-select-option-${index}`"
          :key="option.value"
          type="button"
          tabindex="-1"
          class="app-detail-select-option"
          :class="{
            'is-highlighted': activeIndex === index,
            'is-selected': selectedValue === option.value,
          }"
          role="option"
          :aria-selected="selectedValue === option.value"
          @mousedown.prevent
          @mouseenter="activeIndex = index"
          @click="selectOption(option)"
        >
          <span :title="option.label">{{ option.label }}</span>
        </button>
        <div v-if="loading" class="app-detail-select-empty" role="status">
          <LoaderCircle class="app-detail-select-spinner" aria-hidden="true" />
          {{ loadingText }}
        </div>
        <div v-else-if="!filteredOptions.length" class="app-detail-select-empty">
          {{ emptyText }}
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.order-form-select {
  position: relative;
  width: 100%;
  min-width: 0;
}

.app-detail-combo {
  display: flex;
  width: 100%;
  min-width: 0;
  height: 38px;
  align-items: center;
  overflow: visible;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background-color: #ffffff;
  color: #334155;
  box-shadow: inset 0 1px 2px rgb(15 23 42 / 3%);
  transition: border-color 160ms ease, background-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.app-detail-combo:hover:not(.is-disabled) {
  border-color: #bfdbfe;
  background-color: #ffffff;
  box-shadow: 0 1px 4px rgb(15 23 42 / 6%);
}

.app-detail-combo:focus-within,
.app-detail-combo.is-open {
  border-color: #60a5fa;
  background-color: #ffffff;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
  outline: none;
}

.app-detail-combo.is-active {
  border-color: #bfdbfe;
  background-color: #ffffff;
  color: #2563eb;
  font-weight: 700;
}

.app-detail-combo.is-invalid {
  border-color: #f87171;
}

.app-detail-combo.is-disabled {
  cursor: not-allowed;
  border-color: #e2e8f0;
  background: #f1f5f9;
  color: #94a3b8;
  box-shadow: none;
}

.app-detail-combo-input {
  width: 100%;
  min-width: 0;
  height: 100%;
  flex: 1;
  border: 0;
  border-radius: 6px;
  background: transparent;
  padding: 0 10px;
  color: #0f172a;
  box-shadow: none;
  font-size: 13px;
  font-weight: 700;
  text-align: left;
  outline: none;
}

.app-detail-combo-input.has-clear {
  padding-right: 2px;
}

.app-detail-combo.is-active .app-detail-combo-input {
  color: #2563eb;
}

.app-detail-combo-input::placeholder {
  color: #94a3b8;
  font-weight: 600;
}

.app-detail-combo-input::-webkit-search-cancel-button,
.app-detail-combo-input::-webkit-search-decoration {
  appearance: none;
}

.app-detail-combo-input:disabled {
  cursor: not-allowed;
  color: #94a3b8;
}

.app-detail-combo-clear {
  display: inline-flex;
  width: 30px;
  height: 100%;
  flex: 0 0 30px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: #94a3b8;
  transition: background-color 140ms ease, color 140ms ease;
}

.app-detail-combo-clear:hover,
.app-detail-combo-clear:focus-visible {
  background-color: #fef2f2;
  color: #ef4444;
}

.app-detail-combo-clear svg {
  width: 14px;
  height: 14px;
}

.app-detail-select-menu {
  position: fixed;
  z-index: var(--layer-popover, 1500);
  max-width: calc(100vw - 16px);
  overflow-y: auto;
  border: 1px solid rgb(226 232 240 / 95%);
  border-radius: 8px;
  background: rgb(255 255 255 / 98%);
  padding: 4px;
  box-shadow: 0 12px 30px rgb(15 23 42 / 16%), 0 2px 8px rgb(15 23 42 / 6%);
  backdrop-filter: blur(8px);
}

.app-detail-select-option {
  display: flex;
  width: 100%;
  min-width: 0;
  min-height: 31px;
  align-items: center;
  border: 0;
  border-radius: 5px;
  background: transparent;
  padding: 6px 8px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.15;
  text-align: left;
  transition: background-color 140ms ease, color 140ms ease;
}

.app-detail-select-option span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app-detail-select-option:hover,
.app-detail-select-option.is-highlighted:not(.is-selected) {
  background-color: #eff6ff;
  color: #1d4ed8;
}

.app-detail-select-option.is-selected {
  background-color: #2563eb;
  color: #ffffff;
  box-shadow: 0 4px 10px rgb(37 99 235 / 22%);
}

.app-detail-select-empty {
  display: flex;
  min-height: 44px;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 10px 4px 8px;
  color: #94a3b8;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
}

.app-detail-select-spinner {
  width: 15px;
  height: 15px;
  color: #2563eb;
  animation: order-form-select-spin 900ms linear infinite;
}

@media (max-width: 640px) {
  .app-detail-select-option {
    min-height: 40px;
    padding-block: 9px;
  }
}

@keyframes order-form-select-spin {
  to { transform: rotate(360deg); }
}
</style>
