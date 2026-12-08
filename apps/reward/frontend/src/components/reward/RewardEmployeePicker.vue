<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: String, default: "" },
  employees: { type: Array, default: () => [] },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  inputId: { type: String, default: "" },
  label: { type: String, required: true },
  placeholder: { type: String, default: "请选择员工" },
  describedBy: { type: String, default: "" },
});
const emit = defineEmits(["update:modelValue"]);

const rootRef = ref(null);
const triggerRef = ref(null);
const inputRef = ref(null);
const open = ref(false);
const query = ref("");
const activeIndex = ref(0);
const pickerId = useId();
const listboxId = `${pickerId}-listbox`;
let focusOutTimer = null;
let restoringFocus = false;

const selected = computed(() => props.employees.find((employee) => employee.userId === props.modelValue) || null);
const selectedDisplay = computed(() => {
  if (!selected.value) return "";
  return selected.value.departmentName ? `${selected.value.name} · ${selected.value.departmentName}` : selected.value.name;
});
const visibleEmployees = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  if (!keyword) return props.employees;
  return props.employees.filter((employee) => [
    employee.name,
    employee.userId,
    employee.departmentName,
    ...(employee.departmentNames || []),
  ].some((value) => String(value || "").toLowerCase().includes(keyword)));
});
const activeOptionId = computed(() => open.value && visibleEmployees.value[activeIndex.value]
  ? `${pickerId}-option-${activeIndex.value}`
  : undefined);

async function scrollActiveOptionIntoView() {
  await nextTick();
  if (activeOptionId.value) document.getElementById(activeOptionId.value)?.scrollIntoView?.({ block: "nearest" });
}

async function openMenu() {
  if (props.disabled || restoringFocus) return;
  window.clearTimeout(focusOutTimer);
  query.value = "";
  activeIndex.value = Math.max(0, props.employees.findIndex((employee) => employee.userId === props.modelValue));
  open.value = true;
  await nextTick();
  inputRef.value?.focus?.();
  scrollActiveOptionIntoView();
}

async function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  window.clearTimeout(focusOutTimer);
  focusOutTimer = null;
  open.value = false;
  query.value = "";
  if (restoreFocus && !props.disabled) {
    await nextTick();
    restoringFocus = true;
    triggerRef.value?.focus?.();
    restoringFocus = false;
  }
}

function selectEmployee(employee) {
  if (!employee?.userId || props.disabled) return;
  emit("update:modelValue", employee.userId);
  closeMenu({ restoreFocus: true });
}

function clearSelection() {
  emit("update:modelValue", "");
  openMenu();
}

function employeeOptionLabel(employee) {
  return [employee.name, employee.userId, employee.departmentName || "未分组"].filter(Boolean).join("，");
}

function moveActive(offset) {
  if (!visibleEmployees.value.length) return;
  activeIndex.value = (activeIndex.value + offset + visibleEmployees.value.length) % visibleEmployees.value.length;
  scrollActiveOptionIntoView();
}

function handleInput() {
  activeIndex.value = 0;
}

function handleKeydown(event) {
  if (event.key === "ArrowDown") {
    event.preventDefault();
    moveActive(1);
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    moveActive(-1);
  } else if (event.key === "Enter" && visibleEmployees.value[activeIndex.value]) {
    event.preventDefault();
    selectEmployee(visibleEmployees.value[activeIndex.value]);
  }
}

function handleEscape(event) {
  if (!open.value) return;
  event.preventDefault();
  event.stopPropagation();
  closeMenu({ restoreFocus: true });
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu();
}

function handleFocusOut() {
  window.clearTimeout(focusOutTimer);
  focusOutTimer = window.setTimeout(() => {
    focusOutTimer = null;
    if (open.value && !rootRef.value?.contains(document.activeElement)) closeMenu();
  }, 0);
}

watch(query, () => {
  activeIndex.value = Math.min(activeIndex.value, Math.max(0, visibleEmployees.value.length - 1));
});
watch(() => props.disabled, (disabled) => disabled && closeMenu());
onMounted(() => document.addEventListener("pointerdown", handleDocumentPointerDown, true));
onBeforeUnmount(() => {
  window.clearTimeout(focusOutTimer);
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
});
</script>

<template>
  <div ref="rootRef" class="reward-employee-picker" @focusout="handleFocusOut" @keydown.esc="handleEscape">
    <div v-if="!open" class="reward-employee-control" :class="{ 'is-invalid': invalid, 'is-disabled': disabled }">
      <input :id="inputId || undefined" ref="triggerRef" type="text" readonly :value="selectedDisplay" :title="selectedDisplay || undefined" class="reward-employee-input" :placeholder="placeholder" autocomplete="off" role="combobox" :aria-label="label" aria-haspopup="listbox" :aria-expanded="open" :aria-controls="listboxId" :aria-invalid="invalid || undefined" :aria-describedby="describedBy || undefined" :disabled="disabled" @focus="openMenu" @click="openMenu" @keydown.enter.prevent="openMenu" @keydown.space.prevent="openMenu" />
      <button v-if="selected && !disabled" type="button" class="reward-employee-clear" :aria-label="`清除${label}`" @click.stop="clearSelection"><X :size="14" aria-hidden="true" /></button>
    </div>
    <div v-else class="reward-employee-control is-open">
      <input :id="inputId || undefined" ref="inputRef" v-model="query" class="reward-employee-input" placeholder="搜索姓名、用户标识或部门" maxlength="100" autocomplete="off" role="combobox" :aria-label="label" aria-autocomplete="list" aria-haspopup="listbox" :aria-expanded="open" :aria-controls="listboxId" :aria-activedescendant="activeOptionId" :aria-invalid="invalid || undefined" :aria-describedby="describedBy || undefined" :disabled="disabled" @input="handleInput" @keydown="handleKeydown" />
    </div>
    <div v-if="open" :id="listboxId" class="reward-employee-options" role="listbox" :aria-label="`${label}可选人员`">
      <button v-for="(employee, index) in visibleEmployees" :id="`${pickerId}-option-${index}`" :key="employee.userId" type="button" tabindex="-1" class="reward-employee-option" :class="{ 'is-active': activeIndex === index, 'is-selected': employee.userId === modelValue }" role="option" :aria-label="employeeOptionLabel(employee)" :aria-selected="employee.userId === modelValue" @mousedown.prevent @mouseenter="activeIndex = index" @click="selectEmployee(employee)"><span class="min-w-0"><span class="reward-employee-name">{{ employee.name }}</span><span class="reward-employee-id">{{ employee.userId }}</span></span><span class="reward-employee-departments">{{ employee.departmentName || "未分组" }}</span></button>
      <div v-if="!visibleEmployees.length" class="px-3 py-8 text-center text-sm text-slate-400">无匹配人员</div>
    </div>
  </div>
</template>

<style scoped>
.reward-employee-picker { position: relative; width: 100%; }
.reward-employee-control { display: flex; width: 100%; height: 44px; align-items: center; overflow: hidden; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; transition: border-color 160ms ease, box-shadow 160ms ease; }
.reward-employee-control:hover:not(.is-disabled) { border-color: #93c5fd; }
.reward-employee-control:focus-within, .reward-employee-control.is-open { border-color: #60a5fa; box-shadow: 0 0 0 3px rgb(147 197 253 / 35%); }
.reward-employee-control.is-invalid { border-color: #f87171; box-shadow: 0 0 0 3px rgb(252 165 165 / 22%); }
.reward-employee-control.is-disabled { cursor: not-allowed; background: #f8fafc; opacity: .7; }
.reward-employee-input { width: 100%; min-width: 0; height: 100%; flex: 1; border: 0; background: transparent; padding: 0 12px; color: #0f172a; font-size: 14px; outline: 0; }
.reward-employee-input[readonly] { cursor: pointer; }
.reward-employee-input::placeholder { color: #94a3b8; }
.reward-employee-clear { display: inline-flex; width: 28px; height: 28px; flex-shrink: 0; align-items: center; justify-content: center; margin-right: 8px; border: 0; border-radius: 6px; background: transparent; color: #94a3b8; }
.reward-employee-clear:hover, .reward-employee-clear:focus-visible { background: #f1f5f9; color: #334155; }
.reward-employee-options { position: absolute; z-index: 130; top: calc(100% + 6px); right: 0; left: 0; max-height: 234px; overflow-y: auto; border: 1px solid #e2e8f0; border-radius: 8px; background: #fff; padding: 6px; box-shadow: 0 18px 40px rgb(15 23 42 / 16%); scrollbar-width: none; }
.reward-employee-options::-webkit-scrollbar { display: none; }
.reward-employee-option { display: grid; width: 100%; min-height: 52px; min-width: 0; grid-template-columns: minmax(0, .9fr) minmax(96px, 1.1fr); align-items: center; gap: 12px; border: 0; border-radius: 6px; background: transparent; padding: 7px 12px; color: #334155; text-align: left; }
.reward-employee-name, .reward-employee-id { display: block; overflow-wrap: anywhere; }
.reward-employee-name { font-size: 14px; font-weight: 600; line-height: 20px; }
.reward-employee-id { margin-top: 1px; color: #94a3b8; font-size: 11px; line-height: 16px; }
.reward-employee-departments { overflow-wrap: anywhere; color: #94a3b8; font-size: 12px; line-height: 18px; text-align: right; }
.reward-employee-option:hover, .reward-employee-option.is-active { background: #eff6ff; color: #1d4ed8; }
.reward-employee-option.is-selected { background: #dbeafe; color: #1d4ed8; }
.reward-employee-option:hover .reward-employee-id, .reward-employee-option:hover .reward-employee-departments, .reward-employee-option.is-active .reward-employee-id, .reward-employee-option.is-active .reward-employee-departments, .reward-employee-option.is-selected .reward-employee-id, .reward-employee-option.is-selected .reward-employee-departments { color: #3b82f6; }
</style>
