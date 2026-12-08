<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, LoaderCircle, LockKeyhole, X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  lockedValues: { type: Array, default: () => [] },
  employees: { type: Array, default: () => [] },
  selectedEmployees: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  inputId: { type: String, default: "" },
  maxSelections: { type: Number, default: 50 },
});

const emit = defineEmits(["search", "update:modelValue"]);
const rootRef = ref(null);
const menuRef = ref(null);
const inputRef = ref(null);
const open = ref(false);
const query = ref("");
const queryPending = ref(false);
const menuStyle = ref({});
const pickerId = useId();
const listboxId = `${pickerId}-collaborator-listbox`;

const normalizedLockedValues = computed(() => [...new Set(
  (Array.isArray(props.lockedValues) ? props.lockedValues : [])
    .map((value) => String(value || "").trim())
    .filter(Boolean),
)]);
const selectedValues = computed(() => [...new Set([
  ...normalizedLockedValues.value,
  ...(Array.isArray(props.modelValue) ? props.modelValue : [])
    .map((value) => String(value || "").trim())
    .filter(Boolean),
])]);

const employeeMap = computed(() => {
  const entries = new Map();
  [...props.selectedEmployees, ...props.employees].forEach((employee) => {
    const userId = String(employee?.userId || "").trim();
    if (userId) entries.set(userId, employee);
  });
  return entries;
});

const visibleEmployees = computed(() => {
  const seen = new Set();
  return props.employees.filter((employee) => {
    const userId = String(employee?.userId || "").trim();
    if (!userId || seen.has(userId)) return false;
    seen.add(userId);
    return true;
  });
});

function employeeLabel(userId) {
  return employeeMap.value.get(userId)?.name || userId;
}

function isSelected(userId) {
  return selectedValues.value.includes(userId);
}

function isLocked(userId) {
  return normalizedLockedValues.value.includes(userId);
}

function emitValue(values) {
  emit("update:modelValue", [...new Set([
    ...normalizedLockedValues.value,
    ...values.filter((value) => !normalizedLockedValues.value.includes(value)),
  ])].slice(0, props.maxSelections));
}

async function openMenu() {
  if (props.disabled) return;
  if (!open.value) {
    open.value = true;
    query.value = "";
    queryPending.value = true;
    emit("search", "", { immediate: true });
  }
  await nextTick();
  inputRef.value?.focus?.();
  updateMenuPosition();
}

function closeMenu() {
  open.value = false;
  query.value = "";
  queryPending.value = false;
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
  const maxHeight = Math.max(100, Math.min(preferredHeight, availableSpace - gap));
  menuStyle.value = {
    top: `${Math.max(viewportPadding, openAbove ? anchor.top - maxHeight - gap : anchor.bottom + gap)}px`,
    left: `${Math.max(viewportPadding, anchor.left)}px`,
    width: `${Math.min(anchor.width, window.innerWidth - viewportPadding * 2)}px`,
    maxHeight: `${maxHeight}px`,
  };
}

function refreshDirectory(keyword = "") {
  queryPending.value = true;
  emit("search", keyword, { immediate: true });
}

function handleInput(event) {
  query.value = event.target.value;
  queryPending.value = true;
  emit("search", query.value.trim());
}

function toggleEmployee(employee) {
  if (props.disabled || queryPending.value || !employee?.userId || isLocked(employee.userId)) return;
  const nextValues = [...selectedValues.value];
  const index = nextValues.indexOf(employee.userId);
  if (index >= 0) nextValues.splice(index, 1);
  else if (nextValues.length < props.maxSelections) nextValues.push(employee.userId);
  emitValue(nextValues);
  query.value = "";
  refreshDirectory("");
  nextTick(() => inputRef.value?.focus?.());
}

function removeChoice(userId) {
  if (props.disabled || isLocked(userId)) return;
  emitValue(selectedValues.value.filter((value) => value !== userId));
  nextTick(() => inputRef.value?.focus?.());
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !menuRef.value?.contains(event.target)
  ) closeMenu();
}

function handleDocumentKeydown(event) {
  if (!open.value || event.key !== "Escape") return;
  event.preventDefault();
  closeMenu();
  nextTick(() => inputRef.value?.focus?.());
}

watch(() => props.employees, () => {
  queryPending.value = false;
  nextTick(updateMenuPosition);
});
watch(() => props.loading, (loading) => {
  if (!loading) queryPending.value = false;
});
watch(() => props.disabled, (disabled) => {
  if (disabled) closeMenu();
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("keydown", handleDocumentKeydown);
  window.addEventListener("resize", updateMenuPosition);
  window.addEventListener("scroll", updateMenuPosition, true);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("keydown", handleDocumentKeydown);
  window.removeEventListener("resize", updateMenuPosition);
  window.removeEventListener("scroll", updateMenuPosition, true);
});
</script>

<template>
  <div ref="rootRef" class="help-collaborator-picker relative min-w-0" @mousedown.stop @click.stop>
    <div
      class="help-collaborator-trigger min-h-[34px] w-full"
      :class="{
        'is-active': selectedValues.length,
        'is-open': open,
        'is-invalid': invalid,
        'is-disabled': disabled,
      }"
      @click="openMenu"
    >
      <span
        v-for="userId in selectedValues"
        :key="userId"
        class="help-collaborator-chip"
        :class="{ 'is-locked': isLocked(userId) }"
        :title="isLocked(userId) ? '帮助负责人固定为第一协助人，不能移除' : employeeLabel(userId)"
      >
        <span class="truncate">{{ employeeLabel(userId) }}</span>
        <button
          v-if="!isLocked(userId)"
          type="button"
          class="help-collaborator-chip-remove"
          :aria-label="`移除协助人${employeeLabel(userId)}`"
          :disabled="disabled"
          @click.stop="removeChoice(userId)"
        >
          <X class="h-3 w-3" />
        </button>
        <LockKeyhole v-else class="h-3 w-3 shrink-0 text-blue-500" aria-label="帮助负责人不可移除" />
      </span>
      <input
        :id="inputId || undefined"
        ref="inputRef"
        :value="query"
        class="help-collaborator-search"
        :placeholder="selectedValues.length ? '搜索人员' : loading ? '正在加载人员...' : '请选择协助人'"
        autocomplete="off"
        role="combobox"
        aria-label="协助人"
        aria-autocomplete="list"
        aria-haspopup="listbox"
        :aria-expanded="open"
        :aria-controls="listboxId"
        :aria-invalid="invalid || undefined"
        :disabled="disabled"
        @focus="openMenu"
        @input="handleInput"
        @click.stop
      />
      <LoaderCircle v-if="loading" class="h-3.5 w-3.5 shrink-0 animate-spin text-blue-600" aria-hidden="true" />
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        :id="listboxId"
        ref="menuRef"
        class="help-collaborator-menu"
        :style="menuStyle"
        role="listbox"
        aria-label="选择协助人"
        aria-multiselectable="true"
      >
        <template v-if="!queryPending">
          <button
            v-for="employee in visibleEmployees"
            :key="employee.userId"
            type="button"
            class="help-collaborator-option"
            :class="{ 'is-selected': isSelected(employee.userId), 'is-locked': isLocked(employee.userId) }"
            role="option"
            :aria-selected="isSelected(employee.userId)"
            :aria-disabled="isLocked(employee.userId)"
            :disabled="isLocked(employee.userId)"
            @mousedown.prevent
            @click="toggleEmployee(employee)"
          >
            <span class="help-collaborator-check" :class="{ 'is-checked': isSelected(employee.userId) }">
              <Check class="h-3 w-3" />
            </span>
            <span class="min-w-0 flex-1 truncate text-left">{{ employee.name }}</span>
            <span class="max-w-[45%] truncate text-[11px] font-medium opacity-70">{{ employee.departmentText }}</span>
          </button>
          <div v-if="!visibleEmployees.length && !loading" class="help-collaborator-empty">暂无匹配人员</div>
        </template>
        <div v-if="queryPending || (loading && !visibleEmployees.length)" class="help-collaborator-empty flex items-center justify-center gap-2">
          <LoaderCircle class="h-3.5 w-3.5 animate-spin text-blue-600" />
          正在加载人员...
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.help-collaborator-trigger {
  display: flex;
  min-width: 0;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fff;
  padding: 4px 8px;
  color: #334155;
  box-shadow: inset 0 1px 2px rgb(15 23 42 / 3%);
  cursor: text;
  transition: border-color 160ms ease, box-shadow 160ms ease;
}

.help-collaborator-trigger:hover:not(.is-disabled) { border-color: #bfdbfe; }
.help-collaborator-trigger:focus-within,
.help-collaborator-trigger.is-open { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(96 165 250 / 16%); }
.help-collaborator-trigger.is-active { border-color: #bfdbfe; }
.help-collaborator-trigger.is-invalid { border-color: #f87171; box-shadow: 0 0 0 2px rgb(252 165 165 / 20%); }
.help-collaborator-trigger.is-disabled { cursor: not-allowed; background: #f8fafc; opacity: 0.7; }

.help-collaborator-search {
  width: 8rem;
  min-width: 7rem;
  height: 24px;
  flex: 1;
  border: 0;
  background: transparent;
  padding: 0 2px;
  color: #0f172a;
  font-size: 13px;
  font-weight: 700;
  outline: none;
}

.help-collaborator-search::placeholder { color: #94a3b8; font-weight: 600; }

.help-collaborator-chip {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 4px;
  border: 1px solid #dbeafe;
  border-radius: 6px;
  background: #eff6ff;
  padding: 2px 6px;
  color: #2563eb;
  font-size: 12px;
  font-weight: 700;
  line-height: 18px;
}

.help-collaborator-chip-remove {
  display: inline-flex;
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #60a5fa;
}

.help-collaborator-chip-remove:hover { background: #dbeafe; color: #1d4ed8; }
.help-collaborator-chip.is-locked { border-color: #bfdbfe; background: #dbeafe; color: #1d4ed8; }

.help-collaborator-menu {
  position: fixed;
  z-index: 220;
  max-width: calc(100vw - 16px);
  overflow-y: auto;
  border: 1px solid rgb(226 232 240 / 95%);
  border-radius: 8px;
  background: rgb(255 255 255 / 98%);
  padding: 4px;
  box-shadow: 0 12px 30px rgb(15 23 42 / 16%), 0 2px 8px rgb(15 23 42 / 6%);
  backdrop-filter: blur(8px);
}

.help-collaborator-option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 7px;
  border-radius: 5px;
  padding: 8px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.15;
  transition: background-color 140ms ease, color 140ms ease;
}

.help-collaborator-option:hover { background: #eff6ff; color: #1d4ed8; }
.help-collaborator-option.is-selected { background: #2563eb; color: #fff; box-shadow: 0 4px 10px rgb(37 99 235 / 22%); }
.help-collaborator-option.is-locked { cursor: not-allowed; }

.help-collaborator-check {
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

.help-collaborator-check.is-checked { border-color: #2563eb; background: #2563eb; color: #fff; }
.help-collaborator-option.is-selected .help-collaborator-check.is-checked { border-color: #fff; background: rgb(255 255 255 / 14%); }
.help-collaborator-empty { padding: 16px 4px; color: #94a3b8; text-align: center; font-size: 12px; font-weight: 600; }
</style>
