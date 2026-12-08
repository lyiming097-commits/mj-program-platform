<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "输入搜索" },
  emptyText: { type: String, default: "无匹配选项" },
  searchable: { type: Boolean, default: true },
  multiple: { type: Boolean, default: false },
  menuWidthClass: { type: String, default: "w-48" },
  alignRight: { type: Boolean, default: false },
  ariaLabel: { type: String, default: "详情字段选择" },
  required: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  describedBy: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  matchOption: { type: Function, default: null },
  optionToggleLabel: { type: String, default: "" },
  optionToggleBadgeLabel: { type: String, default: "" },
});

const emit = defineEmits(["change", "update:modelValue", "option-toggle"]);

const rootRef = ref(null);
const menuRef = ref(null);
const singleInputRef = ref(null);
const multiInputRef = ref(null);
const open = ref(false);
const query = ref("");
const menuStyle = ref({});
const controlId = useId();
const menuId = `${controlId}-detail-menu`;
const activeIndex = ref(0);
const hasOptionToggle = computed(() => props.multiple && Boolean(props.optionToggleLabel));
const popupRole = computed(() => hasOptionToggle.value ? "grid" : "listbox");
const optionId = (index) => `${controlId}-detail-option-${index}`;
let restoringFocus = false;

const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "").trim();
    return { ...option, value, label: String(option.label ?? value).trim() || value };
  }
  const value = String(option ?? "").trim();
  return { value, label: value };
}).filter((option) => option.value));

const selectedValue = computed(() => (
  props.multiple ? "" : String(props.modelValue || "").trim()
));

const selectedValues = computed(() => (
  props.multiple
    ? [...new Set((Array.isArray(props.modelValue) ? props.modelValue : [])
      .map((value) => String(value || "").trim()).filter(Boolean))]
    : []
));

const selectedLabel = computed(() => optionLabel(selectedValue.value));

function optionLabel(value) {
  const normalizedValue = String(value || "").trim();
  const option = normalizedOptions.value.find((option) => option.value === normalizedValue);
  return option?.selectedLabel || option?.label || normalizedValue;
}

function optionDetails(value) {
  return normalizedOptions.value.find(option => option.value === value);
}

const singleInputValue = computed(() => (
  open.value ? query.value : selectedLabel.value
));

const singlePlaceholder = computed(() => (
  open.value && selectedLabel.value ? selectedLabel.value : props.placeholder
));

const filteredOptions = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  if (!props.searchable || !keyword) return normalizedOptions.value;
  return normalizedOptions.value.filter((option) => (
    props.matchOption ? props.matchOption(keyword, option) : (option.label.toLowerCase().includes(keyword)
    || option.value.toLowerCase().includes(keyword))
  ));
});

function emitValue(value) {
  emit("update:modelValue", value);
  emit("change", value);
}

async function openMenu() {
  if (props.disabled || restoringFocus) return;
  if (!open.value) {
    query.value = "";
    open.value = true;
  }
  await nextTick();
  if (props.multiple) multiInputRef.value?.focus?.();
  else singleInputRef.value?.focus?.();
  updateMenuPosition();
}

function closeMenu() {
  open.value = false;
  query.value = "";
  menuStyle.value = {};
}

function updateMenuPosition() {
  if (!open.value || !rootRef.value) return;
  const anchor = rootRef.value.getBoundingClientRect();
  const gap = 5;
  const viewportPadding = 8;
  const preferredHeight = 252;
  const spaceBelow = window.innerHeight - anchor.bottom - viewportPadding;
  const spaceAbove = anchor.top - viewportPadding;
  const openAbove = spaceBelow < 160 && spaceAbove > spaceBelow;
  const availableSpace = openAbove ? spaceAbove : spaceBelow;
  const maxHeight = Math.max(0, Math.min(preferredHeight, availableSpace - gap));
  const width = Math.min(props.menuWidthClass.split(/\s+/).includes("w-full") ? anchor.width : (menuRef.value?.offsetWidth || 192), window.innerWidth - viewportPadding * 2);
  const style = {
    top: openAbove ? "auto" : `${Math.max(viewportPadding, anchor.bottom + gap)}px`,
    bottom: openAbove ? `${window.innerHeight - anchor.top + gap}px` : "auto",
    maxHeight: `${maxHeight}px`,
    left: `${Math.max(viewportPadding, Math.min(props.alignRight ? anchor.right - width : anchor.left, window.innerWidth - width - viewportPadding))}px`,
    width: `${width}px`,
    zIndex: rootRef.value.closest('[aria-modal="true"]') ? "var(--mj-layer-dialog-menu, 180)" : "var(--mj-layer-menu, 90)",
  };

  if (props.menuWidthClass.split(/\s+/).includes("w-full")) {
    style.width = `${Math.min(anchor.width, window.innerWidth - viewportPadding * 2)}px`;
  }
  menuStyle.value = style;
}

function isSelected(value) {
  return props.multiple
    ? selectedValues.value.includes(value)
    : selectedValue.value === value;
}

function selectOption(option, restoreInput = true) {
  if (!option?.value || props.disabled) return;
  if (!props.multiple) {
    emitValue(option.value);
    closeMenu();
    return;
  }

  const next = new Set(selectedValues.value);
  if (next.has(option.value)) next.delete(option.value);
  else next.add(option.value);
  emitValue([...next]);
  if (restoreInput) {
    query.value = "";
    nextTick(() => multiInputRef.value?.focus?.());
  }
}

function toggleOptionSetting(option, checked) {
  if (props.disabled) return;
  emit("option-toggle", { value: option.value, checked });
}

function removeChoice(value) {
  if (props.disabled) return;
  emitValue(selectedValues.value.filter((item) => item !== value));
  nextTick(() => multiInputRef.value?.focus?.());
}

function clearSingleChoice() {
  if (props.disabled) return;
  emitValue("");
}

function handleSingleInput(event) {
  query.value = event.target.value;
  if (!open.value) open.value = true;
}

function handleMultiInput(event) {
  query.value = event.target.value;
  if (!open.value) open.value = true;
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !menuRef.value?.contains(event.target)
  ) closeMenu();
}

function handleDocumentKeydown(event) {
  if (!open.value || (!rootRef.value?.contains(event.target) && !menuRef.value?.contains(event.target))) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    closeMenu();
    restoringFocus = true;
    if (props.multiple) multiInputRef.value?.focus?.();
    else singleInputRef.value?.focus?.();
    restoringFocus = false;
    return;
  }
  const inToggleGrid = hasOptionToggle.value && menuRef.value?.contains(event.target);
  if (hasOptionToggle.value && event.key === "Tab" && (inToggleGrid || (!event.shiftKey && event.target === multiInputRef.value))) {
    if (!filteredOptions.value.length) return;
    event.preventDefault();
    event.stopPropagation();
    const cells = document.getElementById(optionId(activeIndex.value))?.querySelectorAll("input");
    if (!inToggleGrid) cells?.[0]?.focus();
    else if (event.shiftKey && event.target.dataset.optionToggle === "true") cells?.[0]?.focus();
    else if (event.shiftKey) multiInputRef.value?.focus();
    else if (event.target.dataset.optionToggle !== "true") cells?.[1]?.focus();
    else {
      // The menu is teleported: return to the next field in the owning form.
      const owner = rootRef.value?.closest('[aria-modal="true"]') || document;
      const controls = [...owner.querySelectorAll('button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [contenteditable="true"], [tabindex="0"]')]
        .filter(element => element.getClientRects().length > 0);
      const next = controls[controls.indexOf(multiInputRef.value) + 1];
      closeMenu();
      restoringFocus = true;
      (next || multiInputRef.value)?.focus();
      restoringFocus = false;
    }
    return;
  }
  if (inToggleGrid && ["ArrowLeft", "ArrowRight", "Enter"].includes(event.key)) {
    event.preventDefault();
    event.stopPropagation();
    if (event.key === "Enter") event.target.click();
    else document.getElementById(optionId(activeIndex.value))?.querySelectorAll("input")[event.key === "ArrowRight" ? 1 : 0]?.focus();
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End", "Enter"].includes(event.key)) return;
  event.preventDefault();
  event.stopPropagation();
  const count = filteredOptions.value.length;
  if (!count) return;
  if (event.key === "Enter") selectOption(filteredOptions.value[activeIndex.value]);
  else if (event.key === "Home") activeIndex.value = 0;
  else if (event.key === "End") activeIndex.value = count - 1;
  else activeIndex.value = (activeIndex.value + (event.key === "ArrowDown" ? 1 : -1) + count) % count;
  if (inToggleGrid) {
    const column = event.target.dataset.optionToggle === "true" ? 1 : 0;
    nextTick(() => document.getElementById(optionId(activeIndex.value))?.querySelectorAll("input")[column]?.focus());
  }
}

watch(query, () => { activeIndex.value = 0; });
watch(open, async (isOpen) => { if (isOpen) { await nextTick(); updateMenuPosition(); } });
watch(activeIndex, async () => { await nextTick(); document.getElementById(optionId(activeIndex.value))?.scrollIntoView({ block: "nearest" }); });
watch(() => props.disabled, (disabled) => { if (disabled) closeMenu(); });

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("keydown", handleDocumentKeydown, true);
  document.addEventListener("focusin", handleDocumentPointerDown, true);
  window.addEventListener("resize", updateMenuPosition);
  window.addEventListener("scroll", updateMenuPosition, true);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("keydown", handleDocumentKeydown, true);
  document.removeEventListener("focusin", handleDocumentPointerDown, true);
  window.removeEventListener("resize", updateMenuPosition);
  window.removeEventListener("scroll", updateMenuPosition, true);
});
</script>

<template>
  <div ref="rootRef" class="starter-detail-picker relative min-w-0" @mousedown.stop @click.stop>
    <div
      v-if="!multiple"
      class="starter-detail-combo h-8 w-full"
      :class="{ 'is-active': selectedValue, 'is-open': open, 'is-invalid': invalid }"
      :aria-expanded="open"
      :aria-haspopup="popupRole"
      :aria-controls="menuId"
    >
      <input
        ref="singleInputRef"
        :value="singleInputValue"
        class="starter-detail-combo-input"
        :placeholder="singlePlaceholder"
        :aria-label="ariaLabel"
        role="combobox"
        :aria-haspopup="popupRole"
        :aria-expanded="open"
        :aria-controls="menuId"
        :aria-activedescendant="open && filteredOptions.length ? optionId(activeIndex) : undefined"
        aria-autocomplete="list"
        :disabled="disabled"
        :required="required"
        :aria-required="required"
        :aria-invalid="invalid"
        :aria-describedby="describedBy || undefined"
        autocomplete="off"
        @focus="openMenu"
        @click="openMenu"
        @keydown.down.prevent="openMenu"
        @input="handleSingleInput"
      />
      <button
        v-if="selectedValue"
        type="button"
        class="starter-detail-combo-clear"
        :aria-label="`清空${ariaLabel}`"
        :disabled="disabled"
        @mousedown.prevent
        @click.stop="clearSingleChoice"
      >
        <X class="h-3.5 w-3.5" />
      </button>
    </div>

    <div
      v-else
      class="starter-detail-multi-trigger min-h-[34px] w-full"
      :class="{ 'is-active': selectedValues.length, 'is-open': open, 'is-invalid': invalid }"
      role="group"
      :aria-expanded="open"
      :aria-haspopup="popupRole"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :aria-required="required"
      :aria-invalid="invalid"
      :aria-describedby="describedBy || undefined"
      @click="openMenu"
    >
      <span
        v-for="value in selectedValues"
        :key="value"
        class="starter-detail-chip"
      >
        <span class="truncate" :title="optionDetails(value)?.description">{{ optionLabel(value) }}</span>
        <span v-if="hasOptionToggle && optionToggleBadgeLabel && optionDetails(value)?.toggleChecked === true" class="starter-detail-chip-badge">{{ optionToggleBadgeLabel }}</span>
        <button
          type="button"
          class="starter-detail-chip-remove"
          :aria-label="`移除${optionLabel(value)}`"
          :disabled="disabled"
          @click.stop="removeChoice(value)"
        >
          <X class="h-3 w-3" />
        </button>
      </span>
      <input
        ref="multiInputRef"
        :value="query"
        class="starter-detail-multi-search"
        :placeholder="selectedValues.length ? searchPlaceholder : placeholder"
        :aria-label="searchPlaceholder"
        role="combobox"
        :aria-haspopup="popupRole"
        :aria-expanded="open"
        :aria-controls="menuId"
        :aria-activedescendant="open && filteredOptions.length ? optionId(activeIndex) : undefined"
        aria-autocomplete="list"
        :disabled="disabled"
        :aria-required="required"
        :aria-invalid="invalid"
        :aria-describedby="describedBy || undefined"
        autocomplete="off"
        @focus="openMenu"
        @input="handleMultiInput"
        @click.stop="openMenu"
        @keydown.down.prevent="openMenu"
      />
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        ref="menuRef"
        :id="menuId"
        class="starter-detail-select-menu"
        :class="menuWidthClass"
        :style="menuStyle"
        :role="popupRole"
        :aria-label="ariaLabel"
        :aria-multiselectable="multiple ? 'true' : undefined"
      >
        <template v-if="hasOptionToggle">
          <div
            v-for="(option, index) in filteredOptions"
            :id="optionId(index)"
            :key="option.value"
            role="row"
            class="starter-detail-toggle-row"
            :class="{ 'is-selected': isSelected(option.value), 'is-highlighted': activeIndex === index }"
            :aria-selected="isSelected(option.value)"
            @focusin="activeIndex = index"
          >
            <div role="gridcell" class="starter-detail-toggle-main">
              <label class="starter-detail-toggle-choice">
                <input
                  type="checkbox"
                  :aria-label="`选择${option.label}`"
                  :aria-describedby="option.description ? `${optionId(index)}-description` : undefined"
                  :checked="isSelected(option.value)"
                  :disabled="disabled"
                  :tabindex="activeIndex === index ? 0 : -1"
                  @change="selectOption(option, false)"
                />
                <span class="starter-detail-toggle-name" :title="option.label">{{ option.label }}</span>
                <span v-if="option.description" :id="`${optionId(index)}-description`" class="starter-detail-toggle-description" :title="option.description">{{ option.description }}</span>
              </label>
            </div>
            <div role="gridcell">
              <label class="starter-detail-toggle-setting">
                <input
                  type="checkbox"
                  data-option-toggle="true"
                  :aria-label="`${option.label}${optionToggleLabel}`"
                  :aria-describedby="option.description ? `${optionId(index)}-description` : undefined"
                  :checked="isSelected(option.value) && option.toggleChecked === true"
                  :disabled="disabled"
                  :tabindex="activeIndex === index ? 0 : -1"
                  @change="toggleOptionSetting(option, $event.target.checked)"
                />
                <span>{{ optionToggleLabel }}</span>
              </label>
            </div>
          </div>
        </template>
        <template v-else>
        <button
          v-for="(option, index) in filteredOptions"
          :key="option.value"
          type="button"
          class="starter-detail-select-option justify-start"
          :class="{ 'is-selected': isSelected(option.value), 'is-highlighted': activeIndex === index }"
          :id="optionId(index)"
          tabindex="-1"
          role="option"
          :aria-selected="isSelected(option.value)"
          @mousedown.prevent
          @click="selectOption(option)"
        >
          <span v-if="multiple" class="starter-detail-option-check" :class="{ 'is-checked': isSelected(option.value) }">
            <Check class="h-3 w-3" />
          </span>
          <span class="min-w-0 flex-1 truncate text-left">{{ option.label }}</span>
        </button>
        </template>
        <div v-if="!filteredOptions.length" class="starter-detail-select-empty">
          {{ emptyText }}
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.starter-detail-combo,
.starter-detail-multi-trigger {
  appearance: none;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background-color: #ffffff;
  color: #334155;
  box-shadow: inset 0 1px 2px rgb(15 23 42 / 3%);
  transition: border-color 160ms ease, background-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.starter-detail-combo {
  display: flex;
  min-width: 0;
  align-items: center;
  overflow: visible;
}

.starter-detail-multi-trigger {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  background-color: #ffffff;
  padding: 4px 8px;
  cursor: pointer;
}

.starter-detail-combo-input,
.starter-detail-multi-search {
  min-width: 0;
  flex: 1;
  border: 0;
  background: transparent;
  color: #0f172a;
  font-size: 13px;
  font-weight: 700;
  outline: none;
}

.starter-detail-combo-input {
  height: 100%;
  padding: 0 6px 0 10px;
  text-align: left;
}

.starter-detail-multi-search {
  width: 8rem;
  height: 24px;
  padding: 0 2px;
}

.starter-detail-combo-input::placeholder,
.starter-detail-multi-search::placeholder {
  color: #94a3b8;
  font-weight: 600;
}

.starter-detail-combo-clear {
  display: inline-flex;
  width: 24px;
  height: 100%;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  color: #94a3b8;
  transition: background-color 140ms ease, color 140ms ease;
}

.starter-detail-combo-clear:hover {
  background-color: #fef2f2;
  color: #ef4444;
}

.starter-detail-combo:hover,
.starter-detail-multi-trigger:hover {
  border-color: #bfdbfe;
  background-color: #ffffff;
  box-shadow: 0 1px 4px rgb(15 23 42 / 6%);
}

.starter-detail-combo:focus-within,
.starter-detail-combo.is-open,
.starter-detail-multi-trigger:focus,
.starter-detail-multi-trigger.is-open {
  border-color: #60a5fa;
  background-color: #ffffff;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
  outline: none;
}

.starter-detail-combo.is-active,
.starter-detail-multi-trigger.is-active {
  border-color: #bfdbfe;
  background-color: #ffffff;
  color: #2563eb;
  font-weight: 700;
}

.starter-detail-combo.is-active .starter-detail-combo-input {
  color: #2563eb;
}

.starter-detail-combo.is-invalid,
.starter-detail-multi-trigger.is-invalid,
.starter-detail-combo.is-invalid:hover,
.starter-detail-multi-trigger.is-invalid:hover,
.starter-detail-combo.is-invalid:focus-within,
.starter-detail-multi-trigger.is-invalid:focus,
.starter-detail-multi-trigger.is-invalid.is-open {
  border-color: #f87171;
  box-shadow: 0 0 0 2px rgb(248 113 113 / 14%);
}

.starter-detail-select-menu {
  position: fixed;
  z-index: var(--mj-layer-menu);
  max-height: 252px;
  max-width: calc(100vw - 16px);
  overflow-y: auto;
  border: 1px solid rgb(226 232 240 / 95%);
  border-radius: 8px;
  background: rgb(255 255 255 / 98%);
  padding: 4px;
  box-shadow: 0 12px 30px rgb(15 23 42 / 16%), 0 2px 8px rgb(15 23 42 / 6%);
  backdrop-filter: blur(8px);
}

.starter-detail-select-option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 7px;
  border-radius: 5px;
  padding: 6px 8px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.15;
  transition: background-color 140ms ease, color 140ms ease;
}

.starter-detail-select-option:hover {
  background-color: #eff6ff;
  color: #1d4ed8;
}

.starter-detail-select-option.is-selected {
  background-color: #2563eb;
  color: #ffffff;
  box-shadow: 0 4px 10px rgb(37 99 235 / 22%);
}

.starter-detail-option-check {
  display: inline-flex;
  width: 15px;
  height: 15px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  background-color: #ffffff;
  color: transparent;
}

.starter-detail-option-check.is-checked {
  border-color: #2563eb;
  background-color: #2563eb;
  color: #ffffff;
}

.starter-detail-select-option.is-selected .starter-detail-option-check.is-checked {
  border-color: #ffffff;
  background-color: rgb(255 255 255 / 14%);
}

.starter-detail-chip {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 4px;
  border: 1px solid #dbeafe;
  border-radius: 6px;
  background-color: #eff6ff;
  padding: 2px 6px;
  color: #2563eb;
  font-size: 12px;
  font-weight: 700;
  line-height: 18px;
}

.starter-detail-chip-remove {
  display: inline-flex;
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #60a5fa;
}

.starter-detail-chip-badge {
  flex-shrink: 0;
  border: 1px solid var(--color-amber-300, #fcd34d);
  border-radius: 4px;
  background: var(--color-amber-100, #fef3c7);
  padding: 2px 6px;
  color: var(--color-amber-700, #b45309);
  font-size: var(--mj-caption-size, 12px);
  font-weight: 600;
  line-height: 1;
}

.starter-detail-chip-remove:hover {
  background-color: #dbeafe;
  color: #1d4ed8;
}

.starter-detail-select-empty {
  padding: 10px 4px 8px;
  color: #94a3b8;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
}


.starter-detail-picker{position:relative;min-width:0}
.starter-detail-combo{height:var(--mj-control-height,36px);width:100%;border-radius:var(--mj-control-radius,8px)}
.starter-detail-multi-trigger{min-height:var(--mj-control-height,36px);width:100%;flex-wrap:wrap;border-radius:var(--mj-control-radius,8px)}
.starter-detail-select-menu{width:192px;box-sizing:border-box}
.starter-detail-select-option{min-height:var(--mj-control-height,36px);border:0;background:transparent;cursor:pointer;text-align:left}
.starter-detail-select-option.is-highlighted:not(.is-selected){background:#eff6ff;outline:1px solid #bfdbfe;outline-offset:-1px}
.starter-detail-select-option.is-selected{background:#2563eb}
.starter-detail-select-option>span:last-child{min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;text-align:left}
.starter-detail-chip>span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.starter-detail-combo-clear,.starter-detail-chip-remove{border:0;background:transparent;cursor:pointer;padding:0}
.starter-detail-combo-clear svg{width:14px;height:14px}
.starter-detail-chip-remove svg,.starter-detail-option-check svg{width:12px;height:12px}
button:disabled{cursor:not-allowed;opacity:.55}

.starter-detail-toggle-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  border-radius: var(--mj-control-radius, 8px);
  color: var(--mj-body, #475569);
  font-size: 13px;
}
.starter-detail-toggle-row:hover,
.starter-detail-toggle-row.is-highlighted,
.starter-detail-toggle-row.is-selected {
  background: var(--mj-primary-soft, #eff6ff);
}
.starter-detail-toggle-main { min-width: 0; }
.starter-detail-toggle-choice,
.starter-detail-toggle-setting {
  display: flex;
  min-height: var(--mj-control-height, 36px);
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  cursor: pointer;
}
.starter-detail-toggle-choice { min-width: 0; }
.starter-detail-toggle-name {
  flex-shrink: 0;
  max-width: 42%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-weight: 600;
}
.starter-detail-toggle-description {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--mj-muted, #64748b);
  font-size: 12px;
}
.starter-detail-toggle-setting {
  white-space: nowrap;
  color: var(--mj-muted, #64748b);
  font-size: 12px;
}
.starter-detail-toggle-row input[type="checkbox"] {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
  margin: 0;
  accent-color: var(--mj-primary, #2563eb);
}
.starter-detail-toggle-row input:focus-visible {
  outline: 2px solid var(--mj-primary, #2563eb);
  outline-offset: 2px;
}
</style>
